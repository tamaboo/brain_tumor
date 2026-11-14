"""Halaman publik 2: User Guide (empat langkah penggunaan untuk tenaga medis)."""
from components.kamus_bahasa import t
from public.ui_halaman import callout, html, inject_css


def _banner():
    html(f"""
    <div class="banner" data-aos="fade-up" style="max-width:100%">
      <span class="eyebrow">{t("guide.eyebrow")}</span>
      <div class="hero-title">{t("guide.title")}</div>
      <p class="hero-sub">{t("guide.sub")}</p>
    </div>""")


def _langkah(nomor: int, judul: str, isi_html: str):
    """Satu langkah bernomor dengan garis putus-putus ke langkah berikutnya."""
    html(f"""<div class="step" data-aos="fade-up"><div class="n">{nomor}</div>
      <div class="card"><div class="big-no">0{nomor}</div><div class="h3">{judul}</div>{isi_html}</div></div>""")


def _isi_langkah_hasil() -> str:
    """Isi langkah 4: contoh citra asli vs heatmap dan cara membacanya."""
    return f"""<p>{t("s4.intro")}</p>
      <div class="demo"><div>{t("demo.orig")}</div><div class="heat">{t("demo.heat")}</div></div>
      <ul><li>{t("s4.l1")}</li><li>{t("s4.l2")}</li><li>{t("s4.l3")}</li></ul>"""


def tampilkan_panduan():
    """Banner judul, empat langkah penggunaan, dan catatan penting."""
    inject_css()
    _banner()
    _langkah(1, t("s1.t"), t("s1.b"))
    _langkah(2, t("s2.t"), t("s2.b"))
    _langkah(3, t("s3.t"), t("s3.b"))
    _langkah(4, t("s4.t"), _isi_langkah_hasil())
    callout(t("note.guide"))