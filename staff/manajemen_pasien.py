"""Patients & MRI: unggah citra MRI, prediksi EfficientNetB2 + Grad-CAM, dan data rekam medis pasien."""
from __future__ import annotations

import time
from datetime import date, datetime
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import streamlit as st
import tensorflow as tf
from keras.models import Model, load_model
from PIL import Image

from components.kamus_bahasa import get_lang, t
from staff.auth import supabase
from staff.ekspor_excel import buat_excel, nama_file_excel
from staff.laporan_pdf import buat_laporan, nama_file_laporan
from staff.penyimpanan_scan import hapus_bukti, ke_png, sha256, unduh_langsung, unggah_bukti, url_thumbnail
from staff.validasi_mri import (
    KEPERCAYAAN_MIN,
    aturan_unggah,
    hasil_tidak_pasti,
    pesan,
    validasi_file,
)

# ==============================================================================
# PENGATURAN
# ==============================================================================
ROOT_DIR = Path(__file__).resolve().parent.parent      # folder proyek (tempat app.py)
MODEL_PATH = ROOT_DIR / "brain_tumor_efficientnetb2.keras"
ASSETS_DIR = ROOT_DIR / "assets"
LOG_WAKTU = ROOT_DIR / "response_times.csv"            # catatan waktu proses (uji BB-09 / ST-09)

PATIENT_TABLE = "patients"
CLASS_NAMES = ["glioma", "meningioma", "notumor", "pituitary"]
IMG_SIZE = (260, 260)
LAST_CONV_LAYER = "top_conv"

JK_DB = ["Laki-laki", "Perempuan"]                     # nilai yang disimpan di database
JK_LABEL = {"Laki-laki": "pat.male", "Perempuan": "pat.female"}
CONTOH_MRI = [("sagittal.jpeg", "tpl.sagittal"), ("axial.jpg", "tpl.axial"), ("coronal.jpeg", "tpl.coronal")]

TXT = {
    "id": {
        "tpl.info": "💡 **Standar Input Medis:** Sistem CAD ini hanya menerima citra MRI otak "
                    "(potongan aksial, koronal, atau sagital). Jangan unggah CT-scan, foto rontgen, atau dokumen.",
        "tpl.hint": "Pastikan gambar yang diunggah menyerupai salah satu potongan MRI berikut:",
        "tpl.sagittal": "Sagital (samping)", "tpl.axial": "Aksial (atas)", "tpl.coronal": "Koronal (depan)",
        "tpl.missing": "⚠️ Gambar contoh (sagittal, axial, coronal) tidak ditemukan di folder assets/.",
        "pat.save": "Simpan",
        "pat.time": "⏱️ Waktu proses: {s:.2f} detik",
        "pat.dup": "❌ Nomor rekam medis {rm} sudah terdaftar. Gunakan nomor lain, "
                   "atau ubah data yang sudah ada di tabel di bawah.",
        "pat.nochg": "Belum ada perubahan pada tabel.",
        "dlg.cancel": "Batal",
        "dlg.save.title": "Konfirmasi Simpan Data Pasien",
        "dlg.save.q": "Periksa kembali data berikut sebelum disimpan ke database rekam medis.",
        "dlg.save.dx": "Diagnosis AI",
        "dlg.save.conf": "Kepercayaan AI",
        "dlg.save.yes": "Ya, simpan",
        "dlg.tbl.title": "Konfirmasi Perubahan Tabel",
        "dlg.tbl.q": "Perubahan berikut akan diterapkan ke database rekam medis:",
        "dlg.tbl.add": "➕ **{n}** baris baru ditambahkan",
        "dlg.tbl.edit": "✏️ **{n}** baris diubah",
        "dlg.tbl.del": "🗑️ **{n}** baris dihapus: {rm}",
        "dlg.tbl.warn": "Data yang dihapus tidak dapat dikembalikan.",
        "dlg.tbl.yes": "Ya, terapkan",
        "pg.search": "Cari nama atau nomor rekam medis",
        "pg.size": "Baris per halaman",
        "pg.prev": "◀ Sebelumnya",
        "pg.next": "Berikutnya ▶",
        "pg.info": "Halaman {h} dari {n} · {total} pasien",
        "pg.note": "Simpan perubahan dulu sebelum pindah halaman, pencarian, atau jumlah baris.",
        "pg.none": "Tidak ada pasien yang cocok dengan pencarian.",
        "pat.nofile": "❌ Citra MRI tidak ditemukan. Unggah ulang citra sebelum menyimpan.",
        "pat.dupimg": "❌ Citra MRI ini sudah tersimpan untuk pasien {rm}. Satu citra MRI hanya boleh dipakai "
                      "untuk satu rekam medis. Unggah citra lain.",
        "col.del": "Hapus",
        "pat.storage_err": "⚠️ Gambar tidak bisa dimuat dari Supabase Storage ({e}). Periksa SUPABASE_KEY di "
                           "Secrets Streamlit Cloud: harus kunci secret (sb_secret_...) yang masih aktif.",
        "pat.db.help": "💡 **Cara Edit:** Klik ganda (double-click) pada sel tabel untuk mengubah teks.\n\n"
                       "🗑️ **Cara Hapus:** Centang kolom **Hapus** pada baris yang ingin dihapus, lalu klik "
                       "**Simpan Perubahan Tabel**.\n\n"
                       "📄 **Cara Download:** Centang kolom **Unduh** untuk laporan PDF, lalu klik **Download** "
                       "di kanan atas tabel.",
        "col.mri": "MRI",
        "col.cam": "Grad-CAM",
        "col.pick": "Unduh",
        "dl.btn": "⬇️ Download",
        "dl.title": "Konfirmasi Download",
        "dl.step1": "**Langkah 1.** Pilih file yang ingin diunduh",
        "dl.opt.pdf": "📄 Laporan PDF, {n} pasien yang dicentang",
        "dl.opt.xls": "📊 Excel seluruh database, {n} pasien",
        "dl.pdf.none": "Untuk laporan PDF, centang kolom **Unduh** di tabel terlebih dahulu.",
        "dl.step2": "**Langkah 2.** Periksa isi file",
        "dl.k.format": "Format",
        "dl.k.file": "Nama file",
        "dl.k.n": "Jumlah pasien",
        "dl.k.isi": "Isi",
        "dl.k.rm": "No. rekam medis",
        "dl.isi.pdf": "Data pasien, hasil AI, MRI, Grad-CAM, penjelasan (bahasa Inggris)",
        "dl.isi.xls": "Semua halaman, thumbnail MRI dan Grad-CAM, ringkasan diagnosis",
        "dl.step3": "**Langkah 3.** Konfirmasi",
        "dl.ack": "Saya memahami file ini berisi data medis rahasia pasien dan hanya akan digunakan "
                  "untuk keperluan klinis atau akademik yang sah.",
        "dl.wait": "Centang konfirmasi di atas untuk mengaktifkan tombol unduh.",
        "dl.go": "⬇️ Unduh sekarang",
    },
    "en": {
        "tpl.info": "💡 **Medical input standard:** This CAD system only accepts brain MRI images "
                    "(axial, coronal, or sagittal slices). Do not upload CT scans, X-ray photos, or documents.",
        "tpl.hint": "Make sure the uploaded image resembles one of the following MRI slices:",
        "tpl.sagittal": "Sagittal (side)", "tpl.axial": "Axial (top)", "tpl.coronal": "Coronal (front)",
        "tpl.missing": "⚠️ Example images (sagittal, axial, coronal) were not found in the assets/ folder.",
        "pat.save": "Save",
        "pat.time": "⏱️ Processing time: {s:.2f} s",
        "pat.dup": "❌ Medical record number {rm} already exists. Use a different number, "
                   "or edit the existing record in the table below.",
        "pat.nochg": "There are no table changes yet.",
        "dlg.cancel": "Cancel",
        "dlg.save.title": "Confirm Patient Record",
        "dlg.save.q": "Check the following data before it is saved to the medical records database.",
        "dlg.save.dx": "AI diagnosis",
        "dlg.save.conf": "AI confidence",
        "dlg.save.yes": "Yes, save",
        "dlg.tbl.title": "Confirm Table Changes",
        "dlg.tbl.q": "The following changes will be applied to the medical records database:",
        "dlg.tbl.add": "➕ **{n}** new row(s) added",
        "dlg.tbl.edit": "✏️ **{n}** row(s) edited",
        "dlg.tbl.del": "🗑️ **{n}** row(s) deleted: {rm}",
        "dlg.tbl.warn": "Deleted records cannot be restored.",
        "dlg.tbl.yes": "Yes, apply",
        "pg.search": "Search name or medical record number",
        "pg.size": "Rows per page",
        "pg.prev": "◀ Previous",
        "pg.next": "Next ▶",
        "pg.info": "Page {h} of {n} · {total} patients",
        "pg.note": "Save your changes before changing the page, search, or row count.",
        "pg.none": "No patients match your search.",
        "pat.nofile": "❌ MRI image not found. Upload the image again before saving.",
        "pat.dupimg": "❌ This MRI image is already stored for patient {rm}. One MRI image can only be used "
                      "for one medical record. Upload a different image.",
        "col.del": "Delete",
        "pat.storage_err": "⚠️ Images could not be loaded from Supabase Storage ({e}). Check SUPABASE_KEY in "
                           "Streamlit Cloud Secrets: it must be an active secret key (sb_secret_...).",
        "pat.db.help": "💡 **How to edit:** double-click a table cell to change its text.\n\n"
                       "🗑️ **How to delete:** tick the **Delete** column on the rows you want to remove, then "
                       "click **Save Table Changes**.\n\n"
                       "📄 **How to download:** tick the **Export** column for a PDF report, then click "
                       "**Download** at the top right of the table.",
        "col.mri": "MRI",
        "col.cam": "Grad-CAM",
        "col.pick": "Export",
        "dl.btn": "⬇️ Download",
        "dl.title": "Confirm Download",
        "dl.step1": "**Step 1.** Choose the file to download",
        "dl.opt.pdf": "📄 PDF report, {n} checked patient(s)",
        "dl.opt.xls": "📊 Excel of the entire database, {n} patients",
        "dl.pdf.none": "For a PDF report, tick the **Export** column in the table first.",
        "dl.step2": "**Step 2.** Review the file",
        "dl.k.format": "Format",
        "dl.k.file": "File name",
        "dl.k.n": "Patients",
        "dl.k.isi": "Contents",
        "dl.k.rm": "Medical record no.",
        "dl.isi.pdf": "Patient data, AI result, MRI, Grad-CAM, explanation (English)",
        "dl.isi.xls": "All pages, MRI and Grad-CAM thumbnails, diagnosis summary",
        "dl.step3": "**Step 3.** Confirm",
        "dl.ack": "I understand this file contains confidential patient medical data and will only be used "
                  "for legitimate clinical or academic purposes.",
        "dl.wait": "Tick the confirmation above to enable the download button.",
        "dl.go": "⬇️ Download now",
    },
}


def L(key: str, **kw) -> str:
    """Teks halaman ini; kunci yang tidak ada di TXT diambil dari kamus_bahasa."""
    teks = TXT.get(get_lang(), {}).get(key) or TXT["id"].get(key)
    if teks is None:
        return t(key, **kw)
    return teks.format(**kw) if kw else teks


# ==============================================================================
# MODEL & GRAD-CAM (XAI)
# ==============================================================================
@st.cache_resource
def load_tumor_model():
    """Memuat model sekali per server; scan pertama lebih lama karena langkah ini."""
    return load_model(MODEL_PATH)


def get_gradcam_heatmap(model, img_array):
    """Mengembalikan (heatmap 0-1, indeks kelas prediksi, probabilitas semua kelas)."""
    base_model = model.get_layer("efficientnetb2")
    grad_base_model = Model(
        inputs=base_model.inputs,
        outputs=[base_model.get_layer(LAST_CONV_LAYER).output, base_model.output],
    )
    with tf.GradientTape() as tape:
        x = model.layers[1](img_array, training=False)          # augmentasi (non-aktif saat inferensi)
        conv_outputs, x = grad_base_model(x, training=False)
        for layer in model.layers[3:]:                          # GAP -> Dropout -> Dense -> Dense
            x = layer(x, training=False)
        predictions = x
        class_idx = tf.argmax(predictions[0])
        loss = predictions[:, class_idx]

    grads = tape.gradient(loss, conv_outputs)
    pooled_grads = tf.reduce_mean(grads, axis=(0, 1, 2))
    heatmap = tf.squeeze(conv_outputs[0] @ pooled_grads[..., tf.newaxis])
    heatmap = tf.maximum(heatmap, 0)
    puncak = tf.reduce_max(heatmap)
    heatmap = heatmap / (puncak if puncak > 0 else 1e-8)

    return heatmap.numpy(), int(class_idx.numpy()), predictions.numpy()[0]


def overlay_heatmap(img, heatmap, alpha=0.4):
    """Menempelkan heatmap Grad-CAM (JET) ke citra RGB. Merah = pengaruh tinggi, biru = rendah."""
    heatmap_resized = cv2.resize(heatmap, (img.shape[1], img.shape[0]))
    heatmap_color = cv2.applyColorMap(np.uint8(255 * heatmap_resized), cv2.COLORMAP_JET)
    # OpenCV menghasilkan urutan BGR, sedangkan st.image menampilkan RGB;
    # tanpa konversi ini merah dan biru tertukar (area penting tampil biru).
    heatmap_color = cv2.cvtColor(heatmap_color, cv2.COLOR_BGR2RGB)
    return cv2.addWeighted(img, 1 - alpha, heatmap_color, alpha, 0)


# ==============================================================================
# DATABASE
# ==============================================================================
def adalah_rm_ganda(error) -> bool:
    """True bila error dari Supabase adalah pelanggaran unique constraint (kode 23505)."""
    teks = str(error)
    return "23505" in teks or "duplicate key" in teks


def rm_sudah_ada(no_rm: str) -> bool:
    """Cek ke database apakah nomor rekam medis sudah dipakai."""
    hasil = (supabase.table(PATIENT_TABLE).select("no_rekam_medis")
             .eq("no_rekam_medis", no_rm).limit(1).execute())
    return bool(hasil.data)


def rm_pemilik_citra(hash_mri: str) -> str | None:
    """Nomor rekam medis yang sudah memakai citra MRI dengan hash ini (None bila belum ada)."""
    try:
        hasil = (supabase.table(PATIENT_TABLE).select("no_rekam_medis")
                 .eq("hash_mri", hash_mri).limit(1).execute())
    except Exception:
        return None
    return hasil.data[0]["no_rekam_medis"] if hasil.data else None


def reset_unggahan():
    """Setelah data tersimpan: kosongkan citra yang diunggah, heatmap, dan hasil AI agar tidak tersimpan dua kali."""
    st.session_state["_versi_upload"] = st.session_state.get("_versi_upload", 0) + 1   # kunci uploader baru
    for k in ("_bukti_scan", "_cam_png", "_probabilitas", "_waktu_tercatat"):
        st.session_state.pop(k, None)
    st.session_state["diagnosis_ai"] = ""
    st.session_state["akurasi_ai"] = 0.0


def catat_waktu(nama_file: str, kelas: str, detik: float):
    """Menambahkan satu pengukuran waktu proses ke response_times.csv."""
    baru = not LOG_WAKTU.exists()
    with open(LOG_WAKTU, "a", encoding="utf-8") as f:
        if baru:
            f.write("timestamp,file,predicted_class,seconds\n")
        f.write(f"{datetime.now().isoformat(timespec='seconds')},{nama_file},{kelas},{detik:.3f}\n")


# ==============================================================================
# BAGIAN-BAGIAN HALAMAN
# ==============================================================================
def tampilkan_template_mri():
    """Contoh potongan MRI yang boleh diunggah."""
    st.info(L("tpl.info"))
    st.write(L("tpl.hint"))
    try:
        for kolom, (berkas, kunci) in zip(st.columns(3), CONTOH_MRI):
            with kolom:
                st.image(Image.open(ASSETS_DIR / berkas).resize((250, 250)), caption=L(kunci))
    except OSError:
        st.warning(L("tpl.missing"))


def proses_mri(model, image) -> str:
    """Prediksi + Grad-CAM, lalu menampilkan citra asli dan heatmap. Mengembalikan nama kelas."""
    img_rgb = np.array(image.convert("RGB"))                    # pastikan 3 kanal
    img_resized = cv2.resize(img_rgb, IMG_SIZE)
    img_batch = np.expand_dims(img_resized, axis=0)

    with st.spinner(t("pat.spinner")):
        heatmap, pred_idx, probabilities = get_gradcam_heatmap(model, img_batch)
        overlayed_img = overlay_heatmap(img_resized, heatmap)

    kelas = CLASS_NAMES[pred_idx]
    st.session_state.diagnosis_ai = kelas.capitalize()
    st.session_state.akurasi_ai = float(probabilities[pred_idx] * 100)
    # Bahan bukti scan: heatmap dan probabilitas semua kelas
    st.session_state["_cam_png"] = ke_png(overlayed_img)
    st.session_state["_probabilitas"] = {
        nama: round(float(p) * 100, 2) for nama, p in zip(CLASS_NAMES, probabilities)
    }

    kolom_asli, kolom_cam = st.columns(2)
    kolom_asli.image(image, caption=t("pat.cap.orig"), width="stretch")
    kolom_cam.image(overlayed_img, caption=t("pat.cap.cam"), width="stretch")
    return kelas


def _tombol_konfirmasi(label_ya: str, tipe_ya: str = "primary") -> bool:
    """Dua tombol Batal / Ya di dalam dialog. Batal menutup dialog; mengembalikan True bila Ya ditekan."""
    batal, ya = st.columns(2)
    if batal.button(L("dlg.cancel"), width="stretch"):
        st.rerun()
    return ya.button(label_ya, type=tipe_ya, width="stretch")


def _selesai(pesan: str, berhasil: bool = True):
    """Menutup dialog dan menampilkan notifikasi setelah halaman dimuat ulang."""
    st.session_state["_notif_pasien"] = (berhasil, pesan)
    st.rerun()


def _dialog_simpan_pasien(data: dict):
    """Popup konfirmasi sebelum data pasien baru disimpan."""
    @st.dialog(L("dlg.save.title"))
    def _dialog():
        st.write(L("dlg.save.q"))
        ringkasan = {
            t("pat.rm"): data["no_rekam_medis"],
            t("pat.name"): data["nama_lengkap"],
            t("pat.age"): data["usia"],
            t("pat.gender"): t(JK_LABEL[data["jenis_kelamin"]]),
            L("dlg.save.dx"): t(f"class.{data['diagnosis_tumor'].lower()}"),
            L("dlg.save.conf"): f"{data['kepercayaan_ai']:.2f}%",
        }
        st.table(pd.DataFrame(ringkasan.items(), columns=["", " "]).set_index(""))
        if not _tombol_konfirmasi(L("dlg.save.yes")):
            return
        bukti = st.session_state.get("_bukti_scan")
        if not bukti:
            st.error(L("pat.nofile"))
            return
        try:
            if rm_sudah_ada(data["no_rekam_medis"]):            # data lama tidak boleh tertimpa
                st.error(L("pat.dup", rm=data["no_rekam_medis"]))
                return
            rm_lain = rm_pemilik_citra(sha256(bukti["mri"]))      # citra yang sama tidak boleh dipakai dua kali
            if rm_lain:
                st.error(L("pat.dupimg", rm=rm_lain))
                return
            # 1) unggah citra MRI asli + Grad-CAM ke Supabase Storage
            kolom_bukti = unggah_bukti(data["no_rekam_medis"], bukti["mri"], bukti["nama"], bukti["cam"])
        except Exception as e:
            st.error(t("pat.fail", e=e))
            return
        try:
            # 2) simpan data pasien beserta path, hash, dan probabilitas
            supabase.table(PATIENT_TABLE).insert(
                {**data, **kolom_bukti, "probabilitas": bukti["prob"]}).execute()
        except Exception as e:
            hapus_bukti([kolom_bukti["path_mri"], kolom_bukti["path_gradcam"]])   # jangan tinggalkan file yatim
            # Cadangan: database tetap menolak duplikat lewat unique constraint
            st.error(L("pat.dup", rm=data["no_rekam_medis"]) if adalah_rm_ganda(e) else t("pat.fail", e=e))
            return
        reset_unggahan()                                        # citra dan hasil AI hilang dari layar
        _selesai(t("pat.ok", nama=data["nama_lengkap"]))

    _dialog()


def formulir_pasien():
    """Formulir rekam medis; hanya ditampilkan bila hasil AI cukup yakin. Simpan lewat popup konfirmasi."""
    st.markdown(t("pat.step2"))
    with st.form("form_pasien", clear_on_submit=True):
        col1, col2 = st.columns(2)
        no_rm = col1.text_input(t("pat.rm"))
        nama = col1.text_input(t("pat.name"))
        umur = col2.number_input(t("pat.age"), min_value=1, max_value=120, value=30)
        jk = col2.selectbox(t("pat.gender"), JK_DB, format_func=lambda v: t(JK_LABEL[v]))
        simpan = st.form_submit_button(L("pat.save"), type="primary")

    if not simpan:
        return
    no_rm, nama = no_rm.strip(), nama.strip()
    if not (no_rm and nama):
        st.warning(t("pat.warn"))
        return
    _dialog_simpan_pasien({
        "no_rekam_medis": no_rm,
        "nama_lengkap": nama,
        "usia": int(umur),
        "jenis_kelamin": jk,
        "diagnosis_tumor": st.session_state.diagnosis_ai,
        "kepercayaan_ai": st.session_state.akurasi_ai,
        "tanggal_scan": str(date.today()),
        "scanned_by": st.session_state.get("current_user", ""),
    })


def _terapkan_perubahan(df: pd.DataFrame, perubahan: dict):
    """Menjalankan hapus, ubah, dan tambah baris ke database (urutan ini agar indeks tetap cocok)."""
    def _kolom_db(baris: dict) -> dict:
        """Kolom gambar (thumbnail) hanya untuk tampilan, tidak dikirim ke database."""
        return {k: v for k, v in baris.items() if k in KOLOM_TAMPIL}

    for idx in perubahan.get("deleted_rows", []):
        baris = df.iloc[idx]
        supabase.table(PATIENT_TABLE).delete().eq("no_rekam_medis", baris["no_rekam_medis"]).execute()
        hapus_bukti([baris.get("path_mri"), baris.get("path_gradcam")])   # citra ikut dihapus
    for idx, data_baru in perubahan.get("edited_rows", {}).items():
        rm = df.iloc[int(idx)]["no_rekam_medis"]
        data_baru = _kolom_db(data_baru)
        if data_baru:
            supabase.table(PATIENT_TABLE).update(data_baru).eq("no_rekam_medis", rm).execute()
    for baris_baru in perubahan.get("added_rows", []):
        supabase.table(PATIENT_TABLE).insert(_kolom_db(baris_baru)).execute()


def _dialog_perubahan_tabel(df: pd.DataFrame, perubahan: dict):
    """Popup ringkasan perubahan tabel (tambah / ubah / hapus) sebelum diterapkan."""
    @st.dialog(L("dlg.tbl.title"))
    def _dialog():
        st.write(L("dlg.tbl.q"))
        tambah = perubahan.get("added_rows", [])
        ubah = perubahan.get("edited_rows", {})
        hapus = perubahan.get("deleted_rows", [])
        if tambah:
            st.markdown(L("dlg.tbl.add", n=len(tambah)))
        if ubah:
            st.markdown(L("dlg.tbl.edit", n=len(ubah)))
        if hapus:
            daftar_rm = ", ".join(str(df.iloc[i]["no_rekam_medis"]) for i in hapus)
            st.markdown(L("dlg.tbl.del", n=len(hapus), rm=daftar_rm))
            st.warning(L("dlg.tbl.warn"))
        if not _tombol_konfirmasi(L("dlg.tbl.yes")):
            return
        # Cek nomor RM baris baru dulu agar tidak ada perubahan yang tersimpan setengah jalan
        rm_baru = [str(b.get("no_rekam_medis") or "").strip() for b in tambah]
        if not all(rm_baru):
            st.error(t("pat.warn"))
            return
        ganda = [rm for rm in rm_baru if rm_sudah_ada(rm)]
        if ganda:
            st.error(L("pat.dup", rm=", ".join(ganda)))
            return
        # Editan dikosongkan (kunci editor baru) karena indeks barisnya tidak berlaku lagi setelah tabel dimuat ulang
        st.session_state["_versi_editor"] = st.session_state.get("_versi_editor", 0) + 1
        try:
            _terapkan_perubahan(df, perubahan)
        except Exception as e:
            _selesai(t("pat.loadfail", e=e), berhasil=False)
        _selesai(t("pat.chgok"))

    _dialog()


UKURAN_HALAMAN = [10, 25, 50]
KOLOM_TAMPIL = ["no_rekam_medis", "nama_lengkap", "usia", "jenis_kelamin", "tanggal_daftar",
                "diagnosis_tumor", "kepercayaan_ai", "tanggal_scan", "scanned_by"]   # kolom id disembunyikan
# Hasil AI adalah bukti: tidak boleh diubah manual lewat tabel
KOLOM_TERKUNCI = ["img_mri", "img_gradcam", "diagnosis_tumor", "kepercayaan_ai", "tanggal_scan", "scanned_by"]
KOLOM_PILIH = "pilih"                                           # centang untuk laporan PDF, tidak disimpan ke DB
KOLOM_HAPUS = "hapus"                                           # centang untuk menghapus baris, tidak disimpan ke DB

# Tombol "Download as CSV" bawaan tabel disembunyikan; diganti tombol Download dengan konfirmasi
CSS_SEMBUNYIKAN_CSV = """
<style>
[data-testid="stElementToolbarButton"]:has(button[aria-label^="Download as CSV"]) {display: none;}
</style>
"""


def _reset_halaman():
    """Pencarian atau jumlah baris berubah: kembali ke halaman 1."""
    st.session_state["_hal_pasien"] = 1


def _ganti_halaman(arah: int):
    st.session_state["_hal_pasien"] = st.session_state.get("_hal_pasien", 1) + arah


def _baris_dihapus(perubahan: dict) -> list[int]:
    return sorted(int(i) for i, d in perubahan.get("edited_rows", {}).items() if d.get(KOLOM_HAPUS))


def _perubahan_data(perubahan: dict) -> dict:
    """Ubah state editor menjadi perubahan data: kolom Hapus = baris dihapus, kolom Unduh diabaikan."""
    hapus = _baris_dihapus(perubahan)
    ubah = {i: {k: v for k, v in d.items() if k in KOLOM_TAMPIL}
            for i, d in perubahan.get("edited_rows", {}).items() if int(i) not in hapus}
    return {
        "edited_rows": {i: d for i, d in ubah.items() if d},
        "added_rows": [{k: v for k, v in b.items() if k in KOLOM_TAMPIL}
                       for b in perubahan.get("added_rows", []) if not b.get(KOLOM_HAPUS)],
        "deleted_rows": hapus,
    }


def _baris_dicentang(df: pd.DataFrame, perubahan: dict) -> pd.DataFrame:
    hapus = set(_baris_dihapus(perubahan))
    idx = sorted(int(i) for i, d in perubahan.get("edited_rows", {}).items()
                 if d.get(KOLOM_PILIH) and int(i) not in hapus)
    return df.iloc[idx]


def _baris_bersih(baris: dict) -> dict:
    """NaN dari pandas diubah menjadi None agar mudah dibaca modul PDF."""
    return {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in baris.items()}


def _reset_dialog_unduh():
    """Setiap kali popup dibuka, pilihan dan centang konfirmasi dimulai dari awal."""
    for k in ("dl_jenis", "dl_setuju"):
        st.session_state.pop(k, None)


def _dialog_unduh(terpilih: pd.DataFrame, semua: pd.DataFrame):
    """Konfirmasi download 3 langkah: pilih file, periksa isi, centang persetujuan. Baru setelah itu bisa diunduh."""
    pengguna = st.session_state.get("current_user", "") or "-"
    kolom_asli = [k for k in semua.columns if k not in ("img_mri", "img_gradcam", KOLOM_PILIH, KOLOM_HAPUS)]
    terpilih = terpilih[kolom_asli].copy()
    semua = semua[kolom_asli].copy()
    daftar_rm = [str(r) for r in terpilih["no_rekam_medis"]]

    def _buat_pdf() -> bytes:                                   # dijalankan saat tombol unduh diklik
        baris = [_baris_bersih(r) for r in terpilih.to_dict("records")]
        paths = {r.get(k) for r in baris for k in ("path_mri", "path_gradcam")}
        gambar = {p: unduh_langsung(p) for p in paths if isinstance(p, str)}
        return buat_laporan(baris, gambar, pengguna)

    def _buat_excel() -> bytes:
        return buat_excel(semua, pengguna, loader=unduh_langsung)

    @st.dialog(L("dl.title"), width="medium")
    def _dialog():
        # Langkah 1: pilih file
        st.markdown(L("dl.step1"))
        opsi = (["pdf"] if daftar_rm else []) + ["excel"]
        jenis = st.radio(
            L("dl.step1"), opsi, key="dl_jenis", label_visibility="collapsed",
            format_func=lambda o: L("dl.opt.pdf", n=len(daftar_rm)) if o == "pdf" else L("dl.opt.xls", n=len(semua)),
        )
        if not daftar_rm:
            st.caption(L("dl.pdf.none"))

        # Langkah 2: ringkasan isi file
        st.markdown(L("dl.step2"))
        if jenis == "pdf":
            nama, data, mime = nama_file_laporan(daftar_rm), _buat_pdf, "application/pdf"
            rincian = {L("dl.k.format"): "PDF", L("dl.k.file"): nama, L("dl.k.n"): len(daftar_rm),
                       L("dl.k.rm"): ", ".join(daftar_rm), L("dl.k.isi"): L("dl.isi.pdf")}
        else:
            nama, data = nama_file_excel(), _buat_excel
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            rincian = {L("dl.k.format"): "Excel (.xlsx)", L("dl.k.file"): nama, L("dl.k.n"): len(semua),
                       L("dl.k.isi"): L("dl.isi.xls")}
        st.table(pd.DataFrame({" ": [str(v) for v in rincian.values()]}, index=list(rincian.keys())))

        # Langkah 3: persetujuan; tombol unduh terkunci sampai dicentang
        st.markdown(L("dl.step3"))
        setuju = st.checkbox(L("dl.ack"), key="dl_setuju")
        if not setuju:
            st.caption(L("dl.wait"))

        batal, unduh = st.columns(2)
        if batal.button(L("dlg.cancel"), width="stretch", key="dl_batal"):
            st.rerun()
        unduh.download_button(L("dl.go"), data, file_name=nama, mime=mime, type="primary",
                              width="stretch", disabled=not setuju, on_click="ignore", key="dl_unduh")

    _dialog()


def editor_database():
    """Tabel pasien dengan pencarian dan pagination; dapat diedit, ditambah, dan dihapus lewat popup konfirmasi."""
    st.divider()
    st.markdown(t("pat.db.title"))
    st.info(L("pat.db.help"))
    st.markdown(CSS_SEMBUNYIKAN_CSV, unsafe_allow_html=True)
    try:
        response = supabase.table(PATIENT_TABLE).select("*").order("no_rekam_medis").execute()
    except Exception as e:
        st.error(t("pat.loadfail", e=e))
        return
    if not response.data:
        st.info(t("pat.empty"))
        return

    semua = pd.DataFrame(response.data)
    semua_lengkap = semua                                       # untuk Excel (tanpa filter pencarian)

    # --- pencarian + jumlah baris per halaman + tombol download ---
    k_cari, k_ukuran, k_unduh = st.columns([3, 1, 1], vertical_alignment="bottom")
    cari = k_cari.text_input(L("pg.search"), key="cari_pasien", on_change=_reset_halaman,
                             placeholder=L("pg.search")).strip().lower()
    ukuran = k_ukuran.selectbox(L("pg.size"), UKURAN_HALAMAN, key="ukuran_pasien", on_change=_reset_halaman)

    if cari:
        cocok = (semua["nama_lengkap"].astype(str).str.lower().str.contains(cari, regex=False)
                 | semua["no_rekam_medis"].astype(str).str.lower().str.contains(cari, regex=False))
        semua = semua[cocok]
    total = len(semua)
    if total == 0:
        st.info(L("pg.none"))
        return

    # --- potong sesuai halaman aktif ---
    jumlah_hal = max(1, -(-total // ukuran))
    hal = min(max(1, st.session_state.get("_hal_pasien", 1)), jumlah_hal)
    st.session_state["_hal_pasien"] = hal
    df = semua.iloc[(hal - 1) * ukuran: hal * ukuran].reset_index(drop=True)   # indeks editor = indeks df ini

    # kunci editor memuat halaman, pencarian, dan ukuran supaya editan satu halaman tidak bocor ke halaman lain
    kunci = f"editor_db_{st.session_state.get('_versi_editor', 0)}_{hal}_{ukuran}_{abs(hash(cari))}"
    df[KOLOM_HAPUS] = False
    df[KOLOM_PILIH] = False
    urutan = [KOLOM_HAPUS, KOLOM_PILIH] + [k for k in KOLOM_TAMPIL if k in df.columns]
    if "path_mri" in df.columns:                                # thumbnail bukti scan
        paths = [p for p in pd.concat([df["path_mri"], df["path_gradcam"]]) if isinstance(p, str)]
        urls, err_storage = url_thumbnail(tuple(paths))
        if err_storage:
            st.warning(L("pat.storage_err", e=err_storage))
        df["img_mri"] = df["path_mri"].map(lambda p: urls.get(p) if isinstance(p, str) else None)
        df["img_gradcam"] = df["path_gradcam"].map(lambda p: urls.get(p) if isinstance(p, str) else None)
        urutan = [KOLOM_HAPUS, KOLOM_PILIH, "img_mri", "img_gradcam"] + urutan[2:]
    st.data_editor(
        df,
        num_rows="add",                                         # hapus lewat kolom Hapus, bukan centang bawaan
        width="stretch",
        hide_index=True,
        key=kunci,
        column_order=urutan,
        row_height=64,
        disabled=[k for k in KOLOM_TERKUNCI if k in df.columns],
        column_config={
            KOLOM_HAPUS: st.column_config.CheckboxColumn(f"🗑️ {L('col.del')}", default=False, width=95),
            KOLOM_PILIH: st.column_config.CheckboxColumn(f"📄 {L('col.pick')}", default=False, width=95),
            "img_mri": st.column_config.ImageColumn(L("col.mri"), width="small"),
            "img_gradcam": st.column_config.ImageColumn(L("col.cam"), width="small"),
        },
    )
    perubahan = st.session_state.get(kunci, {})

    with k_unduh:                                               # tombol di baris pencarian, di atas tabel
        if st.button(L("dl.btn"), width="stretch", key="buka_unduh", on_click=_reset_dialog_unduh):
            _dialog_unduh(_baris_dicentang(df, perubahan), semua_lengkap)

    # --- navigasi halaman ---
    k_prev, k_info, k_next = st.columns([1, 2, 1], vertical_alignment="center")
    k_prev.button(L("pg.prev"), key="hal_prev", disabled=hal <= 1, width="stretch",
                  on_click=_ganti_halaman, args=(-1,))
    k_info.markdown(f"<div style='text-align:center'>{L('pg.info', h=hal, n=jumlah_hal, total=total)}</div>",
                    unsafe_allow_html=True)
    k_next.button(L("pg.next"), key="hal_next", disabled=hal >= jumlah_hal, width="stretch",
                  on_click=_ganti_halaman, args=(1,))
    st.caption(L("pg.note"))

    if not st.button(t("pat.savechg"), type="primary"):
        return

    perubahan = _perubahan_data(perubahan)
    if not any(perubahan.get(k) for k in ("added_rows", "edited_rows", "deleted_rows")):
        st.info(L("pat.nochg"))
        return
    _dialog_perubahan_tabel(df, perubahan)


def _proses_unggahan(model, uploaded_file):
    """Validasi -> prediksi + Grad-CAM -> pencatatan waktu -> hasil atau penguncian penyimpanan."""
    mulai = time.perf_counter()
    image, galat, peringatan = validasi_file(uploaded_file)
    if galat is not None:
        st.error(f"❌ {pesan(galat)}")
        return
    for item in peringatan:
        st.warning(f"⚠️ {pesan(item)}")

    kelas = proses_mri(model, image)
    # Citra asli disimpan apa adanya (byte unggahan) sebagai bukti
    st.session_state["_bukti_scan"] = {
        "mri": uploaded_file.getvalue(),
        "nama": uploaded_file.name,
        "cam": st.session_state["_cam_png"],
        "prob": st.session_state["_probabilitas"],
    }
    detik = time.perf_counter() - mulai                         # validasi + prediksi + Grad-CAM
    st.caption(L("pat.time", s=detik))
    id_file = getattr(uploaded_file, "file_id", uploaded_file.name)
    if st.session_state.get("_waktu_tercatat") != id_file:     # catat sekali per file
        catat_waktu(uploaded_file.name, kelas, detik)
        st.session_state["_waktu_tercatat"] = id_file

    kepercayaan = st.session_state.akurasi_ai
    if hasil_tidak_pasti(kepercayaan):
        st.warning(f"⚠️ {pesan(('val.uncertain', {'conf': f'{kepercayaan:.2f}', 'min': KEPERCAYAAN_MIN}))}")
        st.error(f"🔒 {pesan(('val.blocked', {}))}")
    else:
        st.success(t("pat.result", dx=t(f"class.{kelas}"), conf=kepercayaan))
        formulir_pasien()


# ==============================================================================
# HALAMAN PATIENTS & MRI
# ==============================================================================
@st.fragment
def tampilkan_manajemen_pasien():
    st.markdown(f"<h2 style='text-align: center;'>{t('pat.title')}</h2>", unsafe_allow_html=True)
    st.write(t("pat.intro"))

    notif = st.session_state.pop("_notif_pasien", None)        # dari popup konfirmasi
    if notif:
        berhasil, pesan_notif = notif
        st.toast(pesan_notif, icon="✅" if berhasil else "❌")

    model = load_tumor_model()
    st.session_state.setdefault("diagnosis_ai", "")
    st.session_state.setdefault("akurasi_ai", 0.0)

    with st.expander(t("pat.expander"), expanded=True):
        tampilkan_template_mri()
        st.divider()
        st.caption(aturan_unggah())
        uploaded_file = st.file_uploader(t("pat.upload"), type=None,
                                         key=f"mri_upload_{st.session_state.get('_versi_upload', 0)}")
        # st.stop() sengaja tidak dipakai karena ikut menyembunyikan tabel pasien di bawah
        if uploaded_file is not None:
            _proses_unggahan(model, uploaded_file)

    editor_database()