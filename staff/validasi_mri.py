"""Validasi unggahan citra MRI, dijalankan SEBELUM citra diproses oleh model AI.

Setiap aturan yang gagal mengembalikan kunci pesan (lihat TXT) beserta argumennya,
sehingga alasan penolakan selalu tampil dalam bahasa yang sedang aktif.
"""
import numpy as np
from PIL import Image

from components.kamus_bahasa import get_lang

# ==============================================================================
# AMBANG VALIDASI (Tabel 4.6 skripsi)
# ==============================================================================
MAKS_MB = 10                # ukuran file maksimal (MB)
MIN_SISI = 128              # sisi terpendek minimal (px)
MAKS_RASIO = 1.6            # sisi panjang : sisi pendek; satu irisan MRI mendekati persegi
MAKS_WARNA = 15             # rata-rata selisih antarkanal maksimal (0 = abu-abu murni)
MAKS_WARNA_P90 = 22.5       # persentil ke-90 selisih antarkanal maksimal
MIN_STD = 12                # simpangan baku kecerahan minimal (menolak gambar kosong)
AMBANG_TERANG = 220         # piksel dengan kecerahan di atas nilai ini dianggap terang
MAKS_LATAR_TERANG = 0.60    # proporsi piksel terang maksimal (menolak dokumen/diagram)
KEPERCAYAAN_MIN = 70.0      # persen; di bawah ini hasil AI dianggap tidak pasti

TXT = {
    "id": {
        "val.rules": "Syarat citra: satu irisan MRI otak, format JPG/PNG, maksimal {max} MB, sisi terpendek minimal {min} px.",
        "val.big": "Ukuran file {mb} MB melebihi batas {max} MB. Perkecil atau kompres citra, lalu unggah kembali.",
        "val.corrupt": "File tidak dapat dibaca sebagai gambar (rusak atau bukan gambar yang valid). Unggah citra MRI berformat JPG atau PNG.",
        "val.small": "Resolusi terlalu kecil ({w}×{h} px). Sisi terpendek minimal {min} px.",
        "val.ratio": "Rasio gambar tidak wajar ({w}×{h} px). Satu irisan MRI biasanya mendekati persegi.",
        "val.color": "Ditolak: Gambar mengandung warna, bukan citra MRI skala abu-abu (grayscale). Unggah irisan MRI otak asli, bukan foto, diagram, atau tangkapan layar berwarna.",
        "val.blank": "Ditolak: Gambar hampir kosong atau terlalu seragam. Unggah irisan MRI otak yang jelas.",
        "val.dark": "Ditolak: Latar gambar terlalu terang/putih (bukan karakteristik MRI otak yang berlatar gelap). Jangan unggah dokumen, diagram, atau foto biasa.",
        "val.uncertain": "Hasil tidak pasti: kepercayaan AI hanya {conf}% (batas minimal {min}%). Citra mungkin bukan MRI otak atau kualitasnya kurang baik, sehingga diagnosis tidak ditampilkan dan tidak dapat disimpan.",
        "val.blocked": "Penyimpanan diblokir karena hasil AI tidak pasti. Unggah citra MRI otak yang sesuai.",
    },
    "en": {
        "val.rules": "Image requirements: a single brain MRI slice, JPG/PNG format, at most {max} MB, shortest side at least {min} px.",
        "val.big": "File size {mb} MB exceeds the {max} MB limit. Reduce or compress the image and upload it again.",
        "val.corrupt": "The file cannot be read as an image (corrupted or not a valid image). Upload an MRI image in JPG or PNG format.",
        "val.small": "Resolution is too small ({w}×{h} px). The shortest side must be at least {min} px.",
        "val.ratio": "Unusual image proportions ({w}×{h} px). A single MRI slice is normally close to square.",
        "val.color": "Rejected: This is a colour image, not a grayscale MRI. Upload a real brain MRI slice, not a colour photo, diagram, or screenshot.",
        "val.blank": "Rejected: The image is almost blank or too uniform. Upload a clear brain MRI slice.",
        "val.dark": "Rejected: The image background is too bright/white (unlike a typical dark-background MRI). Do not upload documents, diagrams, or regular photos.",
        "val.uncertain": "Uncertain result: AI confidence is only {conf}% (minimum {min}%). The image may not be a brain MRI or its quality may be poor, so the diagnosis is not shown and cannot be saved.",
        "val.blocked": "Saving is blocked because the AI result is uncertain. Upload a suitable brain MRI image.",
    },
}


# ==============================================================================
# TEKS
# ==============================================================================
def L(key: str, **kw) -> str:
    """Teks validasi dalam bahasa aktif (cadangan: bahasa Indonesia)."""
    teks = TXT.get(get_lang(), {}).get(key) or TXT["id"].get(key, key)
    return teks.format(**kw) if kw else teks


def pesan(item) -> str:
    """Mengubah hasil validasi `(kunci, {argumen})` menjadi kalimat untuk pengguna."""
    kunci, argumen = item
    return L(kunci, **argumen)


def aturan_unggah() -> str:
    """Ringkasan syarat unggahan yang ditampilkan di atas tombol upload."""
    return L("val.rules", max=MAKS_MB, min=MIN_SISI)


# ==============================================================================
# VALIDASI
# ==============================================================================
def _buka_gambar(uploaded_file):
    """Membuka file sebagai citra RGB; mengembalikan None bila file bukan gambar yang valid."""
    try:
        uploaded_file.seek(0)
        Image.open(uploaded_file).verify()          # mendeteksi file rusak sebelum dimuat penuh
        uploaded_file.seek(0)
        return Image.open(uploaded_file).convert("RGB")
    except Exception:
        return None
    finally:
        try:
            uploaded_file.seek(0)                   # agar file masih bisa dibaca ulang oleh pemanggil
        except Exception:
            pass


def validasi_file(uploaded_file):
    """Memeriksa file unggahan dengan aturan pada Tabel 4.6.

    Mengembalikan `(gambar, galat, peringatan)`:
    - `gambar`     citra PIL RGB bila lolos, selain itu None;
    - `galat`      None bila lolos, selain itu `(kunci_pesan, argumen)`;
    - `peringatan` daftar `(kunci_pesan, argumen)` yang tidak menggagalkan unggahan
                   (saat ini selalu kosong; dipertahankan agar pemanggil tidak perlu diubah).
    """
    ukuran_mb = (getattr(uploaded_file, "size", 0) or 0) / 1024 / 1024
    if ukuran_mb > MAKS_MB:
        return None, ("val.big", {"mb": f"{ukuran_mb:.1f}", "max": MAKS_MB}), []

    img = _buka_gambar(uploaded_file)
    if img is None:
        return None, ("val.corrupt", {}), []

    w, h = img.size
    if min(w, h) < MIN_SISI:
        return None, ("val.small", {"w": w, "h": h, "min": MIN_SISI}), []
    if max(w, h) / min(w, h) > MAKS_RASIO:
        return None, ("val.ratio", {"w": w, "h": h}), []

    arr = np.asarray(img).astype(np.int16)
    selisih_kanal = (np.abs(arr[..., 0] - arr[..., 1]) + np.abs(arr[..., 1] - arr[..., 2])) / 2.0
    if selisih_kanal.mean() > MAKS_WARNA or np.percentile(selisih_kanal, 90) > MAKS_WARNA_P90:
        return None, ("val.color", {}), []

    kecerahan = arr.mean(axis=2)
    if kecerahan.std() < MIN_STD:
        return None, ("val.blank", {}), []

    # MRI berlatar gelap (termasuk kelas "no tumor") lolos; gambar dominan putih ditolak
    if (kecerahan > AMBANG_TERANG).mean() > MAKS_LATAR_TERANG:
        return None, ("val.dark", {}), []

    return img, None, []


def hasil_tidak_pasti(kepercayaan_persen: float) -> bool:
    """True bila kepercayaan model di bawah ambang KEPERCAYAAN_MIN."""
    return kepercayaan_persen < KEPERCAYAAN_MIN