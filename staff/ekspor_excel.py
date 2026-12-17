"""Ekspor seluruh database pasien ke Excel (.xlsx) dengan tampilan rapi berbahasa Inggris.

Sheet "Patients": banner + logo, tabel dengan thumbnail MRI dan Grad-CAM per baris,
warna per diagnosis, data bar untuk kepercayaan AI, dan skala warna untuk probabilitas.
Sheet "Summary": kartu ringkasan, tabel jumlah per diagnosis, dan grafik batang.
"""
from __future__ import annotations

import io
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.drawing.image import Image as XLImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor
from openpyxl.formatting.rule import ColorScaleRule, DataBarRule
from openpyxl.styles import Alignment, Border, PatternFill, Side
from openpyxl.styles import Font as _Font
from openpyxl.utils import get_column_letter
from openpyxl.utils.units import pixels_to_EMU
from openpyxl.worksheet.table import Table, TableStyleInfo
from PIL import Image

def Font(**kw):
    """Semua teks memakai Calibri agar tampilan sama di Excel dan aplikasi lain."""
    kw.setdefault("name", "Calibri")
    return _Font(**kw)


ROOT_DIR = Path(__file__).resolve().parent.parent
LOGO_PATH = ROOT_DIR / "logo.png"
NAMA_WEB = "NeuroSight"

KELAS = {"glioma": "Glioma", "meningioma": "Meningioma", "pituitary": "Pituitary Tumor", "notumor": "No Tumor"}
# warna latar dan teks per diagnosis
WARNA_KELAS = {
    "Glioma": ("FDE2E2", "B42318"),
    "Meningioma": ("FEF0C7", "B54708"),
    "Pituitary Tumor": ("EBE9FE", "5925DC"),
    "No Tumor": ("D1FADF", "027A48"),
}
JK = {"laki-laki": "Male", "perempuan": "Female", "male": "Male", "female": "Female"}

NAVY = "0B1B3A"
BIRU = "2F6BFF"
BIRU_MUDA = "EAF0FF"
ABU = "647087"
GARIS = "D2DAEB"

UKURAN_THUMB = 64          # piksel, sisi thumbnail di Excel
TINGGI_BARIS = 54          # poin (~72 px), muat thumbnail + margin

# (judul kolom, lebar, format angka, rata)
KOLOM = [
    ("No.", 8, "0", "center"),
    ("MRI", 11, "@", "center"),
    ("Grad-CAM", 11, "@", "center"),
    ("Medical Record No.", 24, "@", "left"),
    ("Full Name", 24, "@", "left"),
    ("Age", 8, "0", "center"),
    ("Sex", 10, "@", "center"),
    ("Registration Date", 15, "dd mmm yyyy", "center"),
    ("AI Diagnosis", 18, "@", "center"),
    ("AI Confidence (%)", 17, "0.00", "center"),
    ("Glioma (%)", 12, "0.00", "center"),
    ("Meningioma (%)", 15, "0.00", "center"),
    ("Pituitary (%)", 13, "0.00", "center"),
    ("No Tumor (%)", 13, "0.00", "center"),
    ("Scan Date", 14, "dd mmm yyyy", "center"),
    ("Scanned By", 30, "@", "left"),
]
C_MRI, C_CAM, C_DX, C_CONF, C_PROB1, C_PROB4 = 2, 3, 9, 10, 11, 14


# ==============================================================================
# UTILITAS
# ==============================================================================
def _kosong(v) -> bool:
    return v is None or (isinstance(v, float) and pd.isna(v))


def _tanggal(v):
    if _kosong(v) or v == "":
        return None
    try:
        return datetime.fromisoformat(str(v)[:10]).date()
    except ValueError:
        return str(v)


def _angka(v):
    try:
        return None if _kosong(v) else round(float(v), 2)
    except (TypeError, ValueError):
        return None


def _diagnosis(p: dict) -> str:
    nilai = p.get("diagnosis_tumor")
    if _kosong(nilai) or not str(nilai).strip():
        return ""
    dx = str(nilai).strip().lower().replace(" ", "")
    return KELAS.get(dx, str(nilai))


def _punya_gambar(p: dict) -> bool:
    return isinstance(p.get("path_mri"), str) and bool(p.get("path_mri"))


def _nilai_baris(no: int, p: dict) -> list:
    prob = p.get("probabilitas") if isinstance(p.get("probabilitas"), dict) else {}
    usia = p.get("usia")
    return [
        no,
        None if _punya_gambar(p) else "No image",
        None if _punya_gambar(p) else "No image",
        str(p.get("no_rekam_medis") or ""),
        str(p.get("nama_lengkap") or ""),
        None if _kosong(usia) else int(usia),
        JK.get(str(p.get("jenis_kelamin") or "").lower(), p.get("jenis_kelamin") or ""),
        _tanggal(p.get("tanggal_daftar")),
        _diagnosis(p) or "-",
        _angka(p.get("kepercayaan_ai")),
        _angka(prob.get("glioma")),
        _angka(prob.get("meningioma")),
        _angka(prob.get("pituitary")),
        _angka(prob.get("notumor")),
        _tanggal(p.get("tanggal_scan")),
        str(p.get("scanned_by") or ""),
    ]


def _thumbnail(data: bytes | None, sisi: int) -> io.BytesIO | None:
    """Gambar dipersegikan dengan latar hitam, dibuat 2x lebih tajam untuk layar resolusi tinggi."""
    if not data:
        return None
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:
        return None
    im.thumbnail((sisi * 2, sisi * 2))
    kanvas = Image.new("RGB", (sisi * 2, sisi * 2), (12, 14, 20))
    kanvas.paste(im, ((sisi * 2 - im.width) // 2, (sisi * 2 - im.height) // 2))
    buf = io.BytesIO()
    kanvas.save(buf, format="PNG")
    buf.seek(0)
    return buf


def _tempel_gambar(ws, buf: io.BytesIO, kolom: int, baris: int, lebar_px: int, tinggi_px: int,
                   lebar_kolom_px: int, tinggi_baris_px: int):
    """Gambar di tengah sel. Mode twoCell: gambar ikut bergeser saat baris diurutkan atau difilter."""
    img = XLImage(buf)
    dx = max((lebar_kolom_px - lebar_px) // 2, 0)
    dy = max((tinggi_baris_px - tinggi_px) // 2, 0)
    awal = AnchorMarker(col=kolom - 1, colOff=pixels_to_EMU(dx), row=baris - 1, rowOff=pixels_to_EMU(dy))
    akhir = AnchorMarker(col=kolom - 1, colOff=pixels_to_EMU(dx + lebar_px),
                         row=baris - 1, rowOff=pixels_to_EMU(dy + tinggi_px))
    img.anchor = TwoCellAnchor(editAs="twoCell", _from=awal, to=akhir)
    ws.add_image(img)


def _logo() -> io.BytesIO | None:
    try:
        im = Image.open(LOGO_PATH).convert("RGBA")
    except OSError:
        return None
    im = im.crop(im.getchannel("A").getbbox() or im.getbbox())
    latar = Image.new("RGB", im.size, (int(BIRU_MUDA[:2], 16), int(BIRU_MUDA[2:4], 16), int(BIRU_MUDA[4:], 16)))
    latar.paste(im, mask=im.getchannel("A"))
    buf = io.BytesIO()
    latar.save(buf, format="PNG")
    buf.seek(0)
    return buf


def _unduh_semua(paths: list[str], loader: Callable[[str], bytes | None]) -> dict:
    """Unduh banyak gambar sekaligus (paralel) agar ekspor cepat."""
    if not paths:
        return {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        return dict(zip(paths, ex.map(loader, paths)))


def _banner(ws, akhir: str, judul: str, subjudul: str, info: str):
    n_kolom = ws[f"{akhir}1"].column
    isi = PatternFill("solid", fgColor=BIRU_MUDA)
    for r in (1, 2, 3):
        for c in range(1, n_kolom + 1):
            ws.cell(row=r, column=c).fill = isi
    for r, teks, font in (
        (1, judul, Font(size=18, bold=True, color=NAVY)),
        (2, subjudul, Font(size=10, color=ABU)),
        (3, info, Font(size=10, color=ABU)),
    ):
        ws.merge_cells(f"B{r}:{akhir}{r}")
        sel = ws[f"B{r}"]
        sel.value = teks
        sel.font = font
        sel.alignment = Alignment(vertical="center", indent=1)
    ws.row_dimensions[1].height = 30
    ws.row_dimensions[2].height = 16
    ws.row_dimensions[3].height = 18
    for c in range(1, n_kolom + 1):
        ws.cell(row=3, column=c).border = Border(bottom=Side(style="medium", color=BIRU))
    logo = _logo()
    if logo:
        img = XLImage(logo)
        rasio = img.width / max(img.height, 1)
        img.height = 48
        img.width = int(48 * rasio)
        img.anchor = "A1"
        ws.add_image(img)


# ==============================================================================
# SHEET PATIENTS
# ==============================================================================
def _sheet_pasien(ws, rekaman: list[dict], gambar: dict, dibuat_oleh: str):
    n_kolom = len(KOLOM)
    akhir = get_column_letter(n_kolom)
    for c, (_, lebar, _, _) in enumerate(KOLOM, start=1):
        ws.column_dimensions[get_column_letter(c)].width = lebar

    _banner(ws, akhir, f"{NAMA_WEB}  |  Medical Records Database",
            "Brain Tumor Diagnostics with Explainable AI  (EfficientNetB2 + Grad-CAM)",
            f"Generated: {datetime.now().strftime('%d %b %Y, %H:%M')}     Generated by: {dibuat_oleh}"
            f"     Total patients: {len(rekaman)}")

    baris_header = 5
    ws.row_dimensions[4].height = 8
    for c, (judul, _, _, _) in enumerate(KOLOM, start=1):
        sel = ws.cell(row=baris_header, column=c, value=judul)
        sel.font = Font(bold=True, color="FFFFFF", size=10.5)
        sel.fill = PatternFill("solid", fgColor=NAVY)
        sel.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[baris_header].height = 36

    garis = Side(style="thin", color=GARIS)
    tinggi_px = int(TINGGI_BARIS * 96 / 72)
    for i, p in enumerate(rekaman, start=1):
        r = baris_header + i
        ws.row_dimensions[r].height = TINGGI_BARIS
        zebra = PatternFill("solid", fgColor="F7F9FE" if i % 2 == 0 else "FFFFFF")
        for c, nilai in enumerate(_nilai_baris(i, p), start=1):
            _, _, fmt, rata = KOLOM[c - 1]
            sel = ws.cell(row=r, column=c, value=nilai)
            sel.number_format = fmt
            sel.fill = zebra
            sel.border = Border(top=garis, bottom=garis, left=garis, right=garis)
            sel.alignment = Alignment(horizontal=rata, vertical="center", wrap_text=c in (4, 5, 16))
            sel.font = Font(size=10.5, color=NAVY)
            if c in (C_MRI, C_CAM) and nilai:
                sel.font = Font(size=9, italic=True, color="9AA3B5")
            if c == 4:
                sel.font = Font(size=10.5, bold=True, color=NAVY)
            if c == C_DX and nilai in WARNA_KELAS:
                latar, teks = WARNA_KELAS[nilai]
                sel.fill = PatternFill("solid", fgColor=latar)
                sel.font = Font(size=10.5, bold=True, color=teks)

        if _punya_gambar(p):
            for c, kunci in ((C_MRI, "path_mri"), (C_CAM, "path_gradcam")):
                buf = _thumbnail(gambar.get(p.get(kunci)), UKURAN_THUMB)
                if buf:
                    lebar_kolom_px = int(KOLOM[c - 1][1] * 7 + 5)
                    _tempel_gambar(ws, buf, c, r, UKURAN_THUMB, UKURAN_THUMB, lebar_kolom_px, tinggi_px)
                else:
                    ws.cell(row=r, column=c, value="Missing").font = Font(size=9, italic=True, color="B42318")

    if not rekaman:
        return
    akhir_baris = baris_header + len(rekaman)
    tabel = Table(displayName="Patients", ref=f"A{baris_header}:{akhir}{akhir_baris}")
    tabel.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False)
    ws.add_table(tabel)

    kol_conf = get_column_letter(C_CONF)
    ws.conditional_formatting.add(
        f"{kol_conf}{baris_header + 1}:{kol_conf}{akhir_baris}",
        DataBarRule(start_type="num", start_value=0, end_type="num", end_value=100, color="7FA6FF"))
    for c in range(C_PROB1, C_PROB4 + 1):
        kol = get_column_letter(c)
        ws.conditional_formatting.add(
            f"{kol}{baris_header + 1}:{kol}{akhir_baris}",
            ColorScaleRule(start_type="num", start_value=0, start_color="FFFFFF",
                           end_type="num", end_value=100, end_color="9DB8FF"))

    ws.freeze_panes = ws.cell(row=baris_header + 1, column=1)
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 90
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{baris_header}:{baris_header}"
    ws.page_margins.left = ws.page_margins.right = 0.4
    ws.oddFooter.left.text = f"{NAMA_WEB} | Confidential medical information"
    ws.oddFooter.right.text = "Page &P of &N"


# ==============================================================================
# SHEET SUMMARY
# ==============================================================================
def _kartu(ws, kolom: int, judul: str, nilai, format_angka: str = "General"):
    huruf = get_column_letter(kolom)
    huruf2 = get_column_letter(kolom + 1)
    isi = PatternFill("solid", fgColor=BIRU_MUDA)
    ws.merge_cells(f"{huruf}5:{huruf2}5")
    ws.merge_cells(f"{huruf}6:{huruf2}6")
    for r in (5, 6):
        for c in (kolom, kolom + 1):
            ws.cell(row=r, column=c).fill = isi
    ws[f"{huruf}5"] = judul
    ws[f"{huruf}5"].font = Font(size=9.5, color=ABU)
    ws[f"{huruf}5"].alignment = Alignment(horizontal="center", vertical="bottom")
    ws[f"{huruf}6"] = nilai
    ws[f"{huruf}6"].font = Font(size=20, bold=True, color=NAVY)
    ws[f"{huruf}6"].alignment = Alignment(horizontal="center", vertical="center")
    ws[f"{huruf}6"].number_format = format_angka
    for c in (kolom, kolom + 1):
        ws.cell(row=5, column=c).border = Border(top=Side(style="thick", color=BIRU))


def _sheet_ringkasan(ws, rekaman: list[dict], dibuat_oleh: str):
    for c in range(1, 12):
        ws.column_dimensions[get_column_letter(c)].width = 14
    ws.column_dimensions["A"].width = 8
    ws.column_dimensions["B"].width = 19
    _banner(ws, "K", f"{NAMA_WEB}  |  Diagnosis Summary",
            "Overview of AI diagnoses stored in the medical records database",
            f"Generated: {datetime.now().strftime('%d %b %Y, %H:%M')}     Generated by: {dibuat_oleh}")
    ws.row_dimensions[5].height = 20
    ws.row_dimensions[6].height = 34

    total = len(rekaman)
    dx = [_diagnosis(p) or "Unknown" for p in rekaman]
    conf = [c for c in (_angka(p.get("kepercayaan_ai")) for p in rekaman) if c is not None]
    bukti = sum(1 for p in rekaman if _punya_gambar(p))
    _kartu(ws, 2, "Total patients", total)
    _kartu(ws, 4, "With image evidence", bukti)
    _kartu(ws, 6, "Average AI confidence (%)", round(sum(conf) / len(conf), 2) if conf else 0, "0.00")
    _kartu(ws, 8, "Tumor cases", sum(1 for d in dx if d in WARNA_KELAS and d != "No Tumor"))

    # tabel jumlah per diagnosis
    awal = 9
    for c, judul in enumerate(["AI Diagnosis", "Patients", "Share (%)"], start=2):
        sel = ws.cell(row=awal, column=c, value=judul)
        sel.font = Font(bold=True, color="FFFFFF")
        sel.fill = PatternFill("solid", fgColor=NAVY)
        sel.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[awal].height = 22
    urutan = [k for k in WARNA_KELAS if k in dx] + sorted({d for d in dx if d not in WARNA_KELAS})
    garis = Side(style="thin", color=GARIS)
    for i, nama in enumerate(urutan, start=1):
        r = awal + i
        jumlah = dx.count(nama)
        nilai = [nama, jumlah, round(jumlah / max(total, 1) * 100, 2)]
        for c, v in enumerate(nilai, start=2):
            sel = ws.cell(row=r, column=c, value=v)
            sel.border = Border(top=garis, bottom=garis, left=garis, right=garis)
            sel.alignment = Alignment(horizontal="center", vertical="center")
            sel.number_format = "0.00" if c == 4 else "General"
            if c == 2 and nama in WARNA_KELAS:
                latar, teks = WARNA_KELAS[nama]
                sel.fill = PatternFill("solid", fgColor=latar)
                sel.font = Font(bold=True, color=teks)
        ws.row_dimensions[r].height = 20
    r_total = awal + len(urutan) + 1
    for c, v in enumerate(["Total", total, 100.0 if total else 0], start=2):
        sel = ws.cell(row=r_total, column=c, value=v)
        sel.font = Font(bold=True, color=NAVY)
        sel.fill = PatternFill("solid", fgColor=BIRU_MUDA)
        sel.alignment = Alignment(horizontal="center", vertical="center")
        sel.number_format = "0.00" if c == 4 else "General"

    if urutan:
        grafik = BarChart()
        grafik.type = "bar"
        grafik.style = 10
        grafik.title = "Patients per AI Diagnosis"
        grafik.y_axis.title = None
        grafik.x_axis.title = None
        grafik.legend = None
        grafik.y_axis.majorGridlines = None
        grafik.y_axis.majorUnit = 1
        grafik.y_axis.number_format = "0"
        grafik.y_axis.delete = False
        grafik.x_axis.delete = False
        data = Reference(ws, min_col=3, min_row=awal, max_row=awal + len(urutan))
        kategori = Reference(ws, min_col=2, min_row=awal + 1, max_row=awal + len(urutan))
        grafik.add_data(data, titles_from_data=True)
        grafik.set_categories(kategori)
        grafik.series[0].graphicalProperties.solidFill = BIRU
        grafik.series[0].graphicalProperties.line.solidFill = BIRU
        grafik.dataLabels = DataLabelList()
        grafik.dataLabels.showVal = True
        grafik.dataLabels.showCatName = False
        grafik.dataLabels.showSerName = False
        grafik.dataLabels.showLegendKey = False
        grafik.height = 7.5
        grafik.width = 14
        ws.add_chart(grafik, f"F{awal}")

    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True


# ==============================================================================
# FUNGSI UTAMA
# ==============================================================================
def buat_excel(semua: pd.DataFrame, dibuat_oleh: str = "-",
               loader: Callable[[str], bytes | None] | None = None) -> bytes:
    """loader: fungsi path -> bytes untuk mengambil gambar dari Storage. None = tanpa gambar."""
    rekaman = semua.to_dict("records")
    paths = sorted({p.get(k) for p in rekaman for k in ("path_mri", "path_gradcam")
                    if isinstance(p.get(k), str) and p.get(k)})
    gambar = _unduh_semua(paths, loader) if loader else {}

    wb = Workbook()
    _sheet_pasien(wb.active, rekaman, gambar, dibuat_oleh)
    wb.active.title = "Patients"
    _sheet_ringkasan(wb.create_sheet("Summary"), rekaman, dibuat_oleh)

    wb.properties.title = f"{NAMA_WEB} Medical Records"
    wb.properties.creator = NAMA_WEB
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def nama_file_excel() -> str:
    return f"{NAMA_WEB}_Medical_Records_{date.today().strftime('%Y%m%d')}.xlsx"