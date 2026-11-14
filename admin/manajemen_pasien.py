import os
import time
from datetime import date, datetime

import cv2
import numpy as np
import pandas as pd
import streamlit as st
import tensorflow as tf
from keras.models import Model, load_model
from PIL import Image
from supabase import Client, create_client

from admin.validasi_mri import (
    KEPERCAYAAN_MIN,
    aturan_unggah,
    hasil_tidak_pasti,
    pesan,
    validasi_file,
)
from navbar.kamus_bahasa import t

# ==============================================================================
# 1. KONFIGURASI SUPABASE & MODEL AI
# ==============================================================================
BASE_DIR = os.getcwd()

CLASS_NAMES = ["glioma", "meningioma", "notumor", "pituitary"]
IMG_SIZE = (260, 260)
MODEL_FILE = "brain_tumor_efficientnetb2.keras"
LOG_WAKTU = os.path.join(BASE_DIR, "response_times.csv")   # catatan waktu proses (uji BB-09 / ST-09)


@st.cache_resource
def get_supabase_client() -> Client:
    url = st.secrets["SUPABASE_URL"]
    key = st.secrets["SUPABASE_KEY"]
    return create_client(url, key)


supabase = get_supabase_client()


@st.cache_resource
def load_tumor_model():
    model_path = os.path.join(BASE_DIR, MODEL_FILE)
    if os.path.exists(model_path):
        return load_model(model_path)
    return load_model(rf"E:\Skripsi_Web_Tumor\{MODEL_FILE}")


# ==============================================================================
# 2. FUNGSI GRAD-CAM (XAI)
# ==============================================================================
def get_gradcam_heatmap(model, img_array):
    """Mengembalikan (heatmap 0-1, indeks kelas prediksi, probabilitas semua kelas)."""
    base_model = model.get_layer("efficientnetb2")
    grad_base_model = Model(
        inputs=base_model.inputs,
        outputs=[base_model.get_layer("top_conv").output, base_model.output],
    )
    with tf.GradientTape() as tape:
        x = model.layers[1](img_array, training=False)          # layer augmentasi (non-aktif saat inferensi)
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

    max_heatmap = tf.reduce_max(heatmap)
    if max_heatmap == 0:
        max_heatmap = 1e-8
    heatmap = heatmap / max_heatmap

    return heatmap.numpy(), int(class_idx.numpy()), predictions.numpy()[0]


def overlay_heatmap(img, heatmap, alpha=0.4):
    """Menempelkan heatmap Grad-CAM (JET) ke citra RGB. Merah = pengaruh tinggi, biru = rendah."""
    heatmap_resized = cv2.resize(heatmap, (img.shape[1], img.shape[0]))
    heatmap_uint8 = np.uint8(255 * heatmap_resized)
    heatmap_color = cv2.applyColorMap(heatmap_uint8, cv2.COLORMAP_JET)
    # OpenCV menghasilkan urutan BGR, sedangkan st.image menampilkan RGB.
    # Tanpa konversi ini warna merah dan biru tertukar (area penting tampil biru).
    heatmap_color = cv2.cvtColor(heatmap_color, cv2.COLOR_BGR2RGB)
    return cv2.addWeighted(img, 1 - alpha, heatmap_color, alpha, 0)


# ==============================================================================
# 3. BAGIAN-BAGIAN HALAMAN
# ==============================================================================
JK_DB = ["Laki-laki", "Perempuan"]
JK_LABEL = {"Laki-laki": "pat.male", "Perempuan": "pat.female"}


def tampilkan_template_mri():
    """Contoh potongan MRI yang boleh diunggah."""
    st.info("💡 **Standar Input Medis:** Sistem CAD ini hanya menerima citra MRI Otak "
            "(potongan Axial, Coronal, atau Sagittal). Jangan unggah CT-Scan, foto rontgen, atau dokumen.")
    st.write("Harap pastikan gambar yang diunggah menyerupai salah satu format potongan MRI berikut:")
    try:
        contoh = [("sagittal.jpeg", "Sagittal (Samping)"),
                  ("axial.jpg", "Axial (Atas)"),
                  ("coronal.jpeg", "Coronal (Depan)")]
        for kolom, (berkas, keterangan) in zip(st.columns(3), contoh):
            with kolom:
                img = Image.open(os.path.join(BASE_DIR, "assets", berkas)).resize((250, 250))
                st.image(img, caption=keterangan)
    except Exception:
        st.warning("⚠️ Berkas aset template gambar (sagittal, axial, coronal) tidak ditemukan di folder assets/.")


def proses_mri(model, image):
    """Prediksi + Grad-CAM, lalu menampilkan citra asli dan heatmap. Mengembalikan nama kelas."""
    img_rgb = np.array(image.convert("RGB"))                    # pastikan 3 kanal
    img_resized = cv2.resize(img_rgb, IMG_SIZE)
    img_batch = np.expand_dims(img_resized, axis=0)

    with st.spinner(t("pat.spinner")):
        heatmap, pred_class_idx, probabilities = get_gradcam_heatmap(model, img_batch)
        overlayed_img = overlay_heatmap(img_resized, heatmap)

    kelas = CLASS_NAMES[pred_class_idx]
    st.session_state.diagnosis_ai = kelas.capitalize()
    st.session_state.akurasi_ai = float(probabilities[pred_class_idx] * 100)

    col_img1, col_img2 = st.columns(2)
    with col_img1:
        st.image(image, caption=t("pat.cap.orig"), width="stretch")
    with col_img2:
        st.image(overlayed_img, caption=t("pat.cap.cam"), width="stretch")
    return kelas


def pesan_rm_ganda(no_rm):
    """Pesan yang ramah bila nomor rekam medis sudah terdaftar (uji PT-03)."""
    return (f"❌ Medical record number {no_rm} already exists. "
            "Use a different number, or edit the existing record in the table below.")


def adalah_rm_ganda(error) -> bool:
    """True bila error dari Supabase adalah pelanggaran unique constraint (kode 23505)."""
    teks = str(error)
    return "23505" in teks or "duplicate key" in teks


def rm_sudah_ada(no_rm) -> bool:
    """Cek ke database apakah nomor rekam medis sudah dipakai."""
    hasil = supabase.table("patients").select("no_rekam_medis").eq("no_rekam_medis", no_rm).limit(1).execute()
    return bool(hasil.data)


def formulir_pasien():
    """Formulir rekam medis; hanya ditampilkan bila hasil AI cukup yakin."""
    st.markdown(t("pat.step2"))
    with st.form("form_pasien", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1:
            no_rm = st.text_input(t("pat.rm"))
            nama = st.text_input(t("pat.name"))
        with col2:
            umur = st.number_input(t("pat.age"), min_value=1, max_value=120, value=30)
            jk = st.selectbox(t("pat.gender"), JK_DB, format_func=lambda v: t(JK_LABEL[v]))

        if st.form_submit_button("Save", type="primary"):
            no_rm, nama = no_rm.strip(), nama.strip()
            if not (no_rm and nama):
                st.warning(t("pat.warn"))
                return
            try:
                # 1) Cek dulu apakah nomor rekam medis sudah ada (data lama tidak boleh tertimpa)
                if rm_sudah_ada(no_rm):
                    st.error(pesan_rm_ganda(no_rm))
                    return
                # 2) Simpan data baru
                supabase.table("patients").insert({
                    "no_rekam_medis": no_rm,
                    "nama_lengkap": nama,
                    "usia": umur,
                    "jenis_kelamin": jk,
                    "diagnosis_tumor": st.session_state.diagnosis_ai,
                    "kepercayaan_ai": st.session_state.akurasi_ai,
                    "tanggal_scan": str(date.today()),
                    "scanned_by": st.session_state.get("current_user", ""),
                }).execute()
                st.success(t("pat.ok", nama=nama))
            except Exception as e:
                # Cadangan: database tetap menolak duplikat lewat unique constraint
                st.error(pesan_rm_ganda(no_rm) if adalah_rm_ganda(e) else t("pat.fail", e=e))


def editor_database():
    """Tabel pasien yang dapat diedit dan dihapus langsung."""
    st.divider()
    st.markdown(t("pat.db.title"))
    st.info(t("pat.db.help"))
    try:
        response = supabase.table("patients").select("*").execute()
        if not response.data:
            st.info(t("pat.empty"))
            return

        df = pd.DataFrame(response.data)
        st.data_editor(df, num_rows="dynamic", width="stretch", hide_index=True, key="editor_db")

        if st.button(t("pat.savechg"), type="primary"):
            perubahan = st.session_state["editor_db"]
            for idx in perubahan.get("deleted_rows", []):
                supabase.table("patients").delete().eq("no_rekam_medis", df.iloc[idx]["no_rekam_medis"]).execute()
            for idx, edit_data in perubahan.get("edited_rows", {}).items():
                supabase.table("patients").update(edit_data).eq("no_rekam_medis", df.iloc[idx]["no_rekam_medis"]).execute()
            for baris_baru in perubahan.get("added_rows", []):
                try:
                    supabase.table("patients").insert(baris_baru).execute()
                except Exception as e:
                    if adalah_rm_ganda(e):
                        st.error(pesan_rm_ganda(baris_baru.get("no_rekam_medis", "")))
                        return
                    raise
            st.success(t("pat.chgok"))
    except Exception as e:
        st.error(t("pat.loadfail", e=e))


def catat_waktu(nama_file, kelas, detik):
    """Menyimpan satu pengukuran waktu proses ke response_times.csv."""
    baru = not os.path.exists(LOG_WAKTU)
    with open(LOG_WAKTU, "a", encoding="utf-8") as f:
        if baru:
            f.write("timestamp,file,predicted_class,seconds\n")
        f.write(f"{datetime.now().isoformat(timespec='seconds')},{nama_file},{kelas},{detik:.3f}\n")


# ==============================================================================
# 4. HALAMAN MANAJEMEN PASIEN
# ==============================================================================
@st.fragment
def tampilkan_manajemen_pasien():
    st.markdown(f"<h2 style='text-align: center;'>{t('pat.title')}</h2>", unsafe_allow_html=True)
    st.write(t("pat.intro"))

    model = load_tumor_model()
    st.session_state.setdefault("diagnosis_ai", "")
    st.session_state.setdefault("akurasi_ai", 0.0)

    with st.expander(t("pat.expander"), expanded=True):
        tampilkan_template_mri()
        st.divider()
        st.caption(aturan_unggah())

        uploaded_file = st.file_uploader(t("pat.upload"), type=None, key="mri_upload")

        # st.stop() sengaja TIDAK dipakai: st.stop() juga menyembunyikan tabel pasien di bawah.
        if uploaded_file is not None:
            mulai = time.perf_counter()
            image, galat, peringatan = validasi_file(uploaded_file)

            if galat is not None:
                st.error(f"❌ {pesan(galat)}")
            else:
                for item_peringatan in peringatan:
                    st.warning(f"⚠️ {pesan(item_peringatan)}")

                kelas = proses_mri(model, image)
                detik = time.perf_counter() - mulai              # validasi + prediksi + Grad-CAM
                st.caption(f"⏱️ Processing time: {detik:.2f} s")
                id_file = getattr(uploaded_file, "file_id", uploaded_file.name)
                if st.session_state.get("_waktu_tercatat") != id_file:   # catat sekali per file
                    catat_waktu(uploaded_file.name, kelas, detik)
                    st.session_state["_waktu_tercatat"] = id_file

                if hasil_tidak_pasti(st.session_state.akurasi_ai):
                    st.warning(f"⚠️ {pesan(('val.uncertain', {'conf': f'{st.session_state.akurasi_ai:.2f}', 'min': KEPERCAYAAN_MIN}))}")
                    st.error(f"🔒 {pesan(('val.blocked', {}))}")
                else:
                    st.success(t("pat.result", dx=t(f"class.{kelas}"), conf=st.session_state.akurasi_ai))
                    formulir_pasien()

    editor_database()