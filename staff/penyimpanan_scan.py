"""Bukti scan: menyimpan citra MRI asli dan heatmap Grad-CAM ke Supabase Storage.

Alur:
  1. File gambar diunggah ke bucket privat BUCKET (bukan ke tabel).
  2. Tabel patients hanya menyimpan path file + hash SHA-256 + probabilitas 4 kelas.
  3. Saat ditampilkan, hash dihitung ulang. Hash berbeda = file berubah setelah disimpan.

Struktur file di bucket:
  <no_rekam_medis>/<uuid>/mri_asli.<jpg|png>
  <no_rekam_medis>/<uuid>/gradcam.png

Nama pasien tidak dipakai di path agar identitas tidak terbaca dari nama file.
"""
from __future__ import annotations

import hashlib
import io
import time
import uuid
from pathlib import Path

import numpy as np
import streamlit as st
from PIL import Image

from staff.auth import supabase

BUCKET = "mri-scans"
MASA_URL = 3600                      # detik; masa berlaku URL thumbnail
TIPE_KONTEN = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _nama_aman(teks: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(teks)) or "tanpa_rm"


def ke_png(img) -> bytes:
    """numpy array RGB (uint8) atau PIL.Image -> byte PNG."""
    if not isinstance(img, Image.Image):
        img = Image.fromarray(np.asarray(img, dtype=np.uint8))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()


def _bucket():
    return supabase.storage.from_(BUCKET)


def _coba_ulang(fungsi, *args, percobaan: int = 3):
    """Ulangi panggilan Storage bila gagal sesaat (koneksi putus setelah server lama idle, timeout)."""
    for i in range(percobaan):
        try:
            return fungsi(*args)
        except Exception:
            if i == percobaan - 1:
                raise
            time.sleep(0.6 * (i + 1))


def unggah_bukti(no_rm: str, mri_bytes: bytes, nama_file_asli: str, gradcam_png: bytes) -> dict:
    """Unggah MRI asli (byte apa adanya) + Grad-CAM. Mengembalikan kolom untuk tabel patients."""
    ext = Path(nama_file_asli).suffix.lower()
    if ext not in TIPE_KONTEN:
        ext = ".png"
    folder = f"{_nama_aman(no_rm)}/{uuid.uuid4()}"
    path_mri = f"{folder}/mri_asli{ext}"
    path_cam = f"{folder}/gradcam.png"

    _bucket().upload(path_mri, mri_bytes, {"content-type": TIPE_KONTEN[ext], "upsert": "false"})
    try:
        _bucket().upload(path_cam, gradcam_png, {"content-type": "image/png", "upsert": "false"})
    except Exception:
        hapus_bukti([path_mri])
        raise

    return {
        "path_mri": path_mri,
        "path_gradcam": path_cam,
        "hash_mri": sha256(mri_bytes),
        "hash_gradcam": sha256(gradcam_png),
    }


def hapus_bukti(paths) -> None:
    """Hapus file dari bucket. Kegagalan diabaikan agar tidak membatalkan operasi database."""
    paths = [p for p in paths if isinstance(p, str) and p]   # lewati None/NaN
    if not paths:
        return
    try:
        _bucket().remove(paths)
    except Exception:
        pass


@st.cache_data(ttl=MASA_URL - 300, show_spinner=False)
def _url_thumbnail(paths: tuple) -> tuple[dict, list]:
    """Signed URL untuk banyak file sekaligus. Error dilempar agar kegagalan TIDAK ikut tersimpan di cache."""
    paths = [p for p in paths if p]
    if not paths:
        return {}, []
    hasil = _coba_ulang(_bucket().create_signed_urls, paths, MASA_URL)
    urls = {h["path"]: h["signedURL"] for h in hasil if not h.get("error") and h.get("signedURL")}
    gagal = [f"{h.get('path')}: {h.get('error')}" for h in hasil if h.get("error")]
    if paths and not urls:                      # semua gagal: jangan di-cache
        raise RuntimeError("; ".join(gagal[:3]) or "Storage tidak mengembalikan URL")
    return urls, gagal


def url_thumbnail(paths: tuple) -> tuple[dict, str | None]:
    """Mengembalikan ({path: url}, pesan_error). pesan_error None bila semua berhasil."""
    try:
        urls, gagal = _url_thumbnail(paths)
    except Exception as e:
        return {}, f"{type(e).__name__}: {e}"
    return urls, (f"{len(gagal)} file gagal dimuat, contoh: {gagal[0]}" if gagal else None)


@st.cache_data(ttl=600, show_spinner=False)
def unduh(path: str) -> bytes | None:
    try:
        return _coba_ulang(_bucket().download, path)
    except Exception:
        return None


def unduh_langsung(path: str) -> bytes | None:
    """Tanpa cache Streamlit. Aman dipanggil dari callable download_button (berjalan di thread terpisah)."""
    try:
        return _coba_ulang(_bucket().download, path)
    except Exception:
        return None