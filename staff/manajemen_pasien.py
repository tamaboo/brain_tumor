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
        try:
            if rm_sudah_ada(data["no_rekam_medis"]):            # data lama tidak boleh tertimpa
                st.error(L("pat.dup", rm=data["no_rekam_medis"]))
                return
            supabase.table(PATIENT_TABLE).insert(data).execute()
        except Exception as e:
            # Cadangan: database tetap menolak duplikat lewat unique constraint
            st.error(L("pat.dup", rm=data["no_rekam_medis"]) if adalah_rm_ganda(e) else t("pat.fail", e=e))
            return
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
    for idx in perubahan.get("deleted_rows", []):
        rm = df.iloc[idx]["no_rekam_medis"]
        supabase.table(PATIENT_TABLE).delete().eq("no_rekam_medis", rm).execute()
    for idx, data_baru in perubahan.get("edited_rows", {}).items():
        rm = df.iloc[int(idx)]["no_rekam_medis"]
        supabase.table(PATIENT_TABLE).update(data_baru).eq("no_rekam_medis", rm).execute()
    for baris_baru in perubahan.get("added_rows", []):
        supabase.table(PATIENT_TABLE).insert(baris_baru).execute()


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


def _reset_halaman():
    """Pencarian atau jumlah baris berubah: kembali ke halaman 1."""
    st.session_state["_hal_pasien"] = 1


def _ganti_halaman(arah: int):
    st.session_state["_hal_pasien"] = st.session_state.get("_hal_pasien", 1) + arah


def editor_database():
    """Tabel pasien dengan pencarian dan pagination; dapat diedit, ditambah, dan dihapus lewat popup konfirmasi."""
    st.divider()
    st.markdown(t("pat.db.title"))
    st.info(t("pat.db.help"))
    try:
        response = supabase.table(PATIENT_TABLE).select("*").order("no_rekam_medis").execute()
    except Exception as e:
        st.error(t("pat.loadfail", e=e))
        return
    if not response.data:
        st.info(t("pat.empty"))
        return

    semua = pd.DataFrame(response.data)

    # --- pencarian + jumlah baris per halaman ---
    k_cari, k_ukuran = st.columns([3, 1])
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
    urutan = [k for k in KOLOM_TAMPIL if k in df.columns]
    st.data_editor(df, num_rows="dynamic", width="stretch", hide_index=True, key=kunci, column_order=urutan)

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

    perubahan = st.session_state[kunci]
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
        uploaded_file = st.file_uploader(t("pat.upload"), type=None, key="mri_upload")
        # st.stop() sengaja tidak dipakai karena ikut menyembunyikan tabel pasien di bawah
        if uploaded_file is not None:
            _proses_unggahan(model, uploaded_file)

    editor_database()