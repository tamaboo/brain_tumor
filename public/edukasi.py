"""Halaman publik 1: Home & Education."""
import streamlit as st

from components.kamus_bahasa import t
from public.ui_halaman import (
    IC_CHIP,
    IC_EYE,
    IC_GLIOMA,
    IC_LAYERS,
    IC_MENINGIOMA,
    IC_PITUITARY,
    IC_SHIELD,
    IC_TARGET,
    brain_3d,
    callout,
    card,
    fact,
    html,
    inject_css,
)

CHIPS_TEKNOLOGI = ["Explainable AI", "EfficientNetB2", "Grad-CAM"]


def _hero():
    with st.container(key="hero"):
        kiri, kanan = st.columns([1, 1.1], gap="large", vertical_alignment="center")
        with kiri:
            chips = "".join(f"<span>{c}</span>" for c in CHIPS_TEKNOLOGI)
            html(f"""
            <div data-aos="fade-up">
              <span class="pill">{t("hero.eyebrow")}</span>
              <div class="hero-title">{t("hero.title")}</div>
              <p class="hero-sub">{t("hero.sub")}</p>
              <div class="chips">{chips}</div>
            </div>""")
        with kanan:
            brain_3d(450)


def _fakta():
    html('<div class="facts">'
         + fact(IC_LAYERS, t("fact1.t"), t("fact1.d"), 0)
         + fact(IC_EYE, t("fact2.t"), t("fact2.d"), 100)
         + fact(IC_TARGET, t("fact3.t"), t("fact3.d"), 200)
         + fact(IC_SHIELD, t("fact4.t"), t("fact4.d"), 300)
         + '</div>')


def _apa_itu_tumor():
    html(f"""
    <div class="panel" data-aos="fade-up"><span class="eyebrow">{t("what.eyebrow")}</span>
    <div class="big">{t("what.body")}</div></div>""")


def _subtipe_tumor():
    html(f"""
    <div class="sec" data-aos="fade-up"><div class="h2">{t("sub.title")} <small>{t("sub.small")}</small></div></div>""")
    kolom = st.columns(3, gap="medium")
    subtipe = [
        ("01", "glioma.tag", "class.glioma", "glioma.body", IC_GLIOMA),
        ("02", "mening.tag", "class.meningioma", "mening.body", IC_MENINGIOMA),
        ("03", "pit.tag", "class.pituitary", "pit.body", IC_PITUITARY),
    ]
    for i, (no, tag, judul, isi, ikon) in enumerate(subtipe):
        with kolom[i]:
            card(no, t(tag), t(judul), t(isi), ikon, delay=i * 120)


def _tentang_xai():
    with st.container(key="xai"):
        html(f"""
        <div class="xai-h" data-aos="fade-up"><span class="eyebrow">{t("xai.eyebrow")}</span>
        <div class="h2">{t("xai.title")}</div><p>{t("xai.p")}</p></div>""")
        kiri, kanan = st.columns(2, gap="medium")
        with kiri:
            card("01", t("xai.c1.tag"), "EfficientNetB2", t("xai.c1.body"), IC_CHIP)
        with kanan:
            card("02", t("xai.c2.tag"), "Grad-CAM", t("xai.c2.body"), IC_EYE, delay=120)
        html(f"""<div class="xai-h" data-aos="fade-up"><div class="legend"></div>
          <div class="legend-l"><span>{t("legend.low")}</span><span>{t("legend.high")}</span></div></div>""")


def tampilkan_edukasi():
    """Hero + model otak 3D, fakta singkat, penjelasan tumor otak, subtipe tumor, dan XAI."""
    inject_css()
    _hero()
    _fakta()
    _apa_itu_tumor()
    _subtipe_tumor()
    _tentang_xai()
    callout(t("note.edu"))