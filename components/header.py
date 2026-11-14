"""Header aplikasi: logo + nama brand, tombol bahasa ID | EN, dan splash screen pembuka."""
import base64
import io
from pathlib import Path
from urllib.parse import quote

import streamlit as st
from PIL import Image, ImageChops

from components.kamus_bahasa import get_lang, set_lang, t

# ==============================================================================
# PENGATURAN BRAND (ubah di sini saja)
# ==============================================================================
ROOT_DIR = Path(__file__).resolve().parent.parent      # folder proyek (tempat app.py)
LOGO_PATH = ROOT_DIR / "assets" / "logo.png"
NAMA_DEPAN = "Neuro"                                    # bagian berwarna gelap
NAMA_BELAKANG = "Sight"                                 # bagian berwarna biru
LOGO_UKURAN = 96                                        # px, logo di header
LOGO_BIRU = False                                       # True = logo hijau diubah menjadi biru
TAMPILKAN_SPLASH = True                                 # layar pembuka saat web pertama kali dibuka
DURASI_SPLASH = 2.6                                     # detik sebelum splash memudar

FONT = "'Plus Jakarta Sans',system-ui,sans-serif"
_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".webp": "image/webp", ".svg": "image/svg+xml", ".gif": "image/gif"}


# ==============================================================================
# LOGO
# ==============================================================================
def cari_logo():
    """Path logo: LOGO_PATH bila ada, selain itu file bernama *logo* di root atau assets/."""
    if LOGO_PATH.is_file():
        return LOGO_PATH
    for folder in (ROOT_DIR / "assets", ROOT_DIR):
        for f in sorted(folder.iterdir()) if folder.is_dir() else []:
            if f.is_file() and f.suffix.lower() in _MIME and "logo" in f.stem.lower():
                return f
    return None


def _potong_tepi(raw: bytes) -> bytes:
    """Memotong area transparan (atau putih) di sekeliling logo agar tampil lebih besar."""
    im = Image.open(io.BytesIO(raw)).convert("RGBA")
    bbox = im.getchannel("A").point(lambda v: 255 if v > 20 else 0).getbbox()
    if bbox is None or bbox == (0, 0, *im.size):        # tidak ada transparansi -> buang tepi putih
        selisih = ImageChops.difference(im.convert("RGB"), Image.new("RGB", im.size, (255, 255, 255)))
        bbox = selisih.convert("L").point(lambda v: 255 if v > 12 else 0).getbbox()
    if bbox:
        im = im.crop(bbox)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


@st.cache_data(show_spinner=False)
def logo_data_uri(path_str: str) -> str:
    """Logo sebagai data URI (disimpan di cache agar file tidak dibaca ulang setiap rerun)."""
    p = Path(path_str)
    raw, mime = p.read_bytes(), _MIME.get(p.suffix.lower(), "image/png")
    if p.suffix.lower() != ".svg":
        try:
            raw, mime = _potong_tepi(raw), "image/png"
        except Exception:
            pass                                       # gambar asli tetap dipakai
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


def logo_img_tag() -> str:
    """Tag <img> logo, atau string kosong bila logo tidak ditemukan."""
    logo = cari_logo()
    return f'<img src="{logo_data_uri(str(logo))}" alt="logo">' if logo else ""


def _nama_brand_html() -> str:
    return f'<div class="nm">{NAMA_DEPAN}<span>{NAMA_BELAKANG}</span></div>'


# ==============================================================================
# TOMBOL BAHASA ID | EN
# ==============================================================================
_FLAG_ID = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 3 2'><rect width='3' height='1' fill='#E70011'/>"
            "<rect y='1' width='3' height='1' fill='#fff'/></svg>")
_FLAG_EN = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 60 30'><clipPath id='s'><path d='M0,0 v30 h60 v-30 z'/></clipPath>"
            "<clipPath id='t'><path d='M30,15 h30 v15 z v15 h-30 z h-30 v-15 z v-15 h30 z'/></clipPath>"
            "<g clip-path='url(#s)'><path d='M0,0 v30 h60 v-30 z' fill='#012169'/>"
            "<path d='M0,0 L60,30 M60,0 L0,30' stroke='#fff' stroke-width='6'/>"
            "<path d='M0,0 L60,30 M60,0 L0,30' clip-path='url(#t)' stroke='#C8102E' stroke-width='4'/>"
            "<path d='M30,0 v30 M0,15 h60' stroke='#fff' stroke-width='10'/>"
            "<path d='M30,0 v30 M0,15 h60' stroke='#C8102E' stroke-width='6'/></g></svg>")


def _svg_uri(svg: str) -> str:
    return "data:image/svg+xml;utf8," + quote(svg)


LANG_CSS = """
<style>
.st-key-lang_wrap{display:flex;justify-content:flex-end}
.st-key-lang_wrap [data-testid="stHorizontalBlock"]{gap:0!important;width:fit-content;background:#fff;border:1px solid #DCE5FA;
  border-radius:999px;padding:3px;box-shadow:0 8px 20px -14px rgba(47,107,255,.6)}
.st-key-lang_wrap [data-testid="stColumn"]{width:auto!important;flex:0 0 auto!important;min-width:0!important}
.st-key-lang_wrap button{display:flex;align-items:center;justify-content:center;gap:.5rem;min-height:2.2rem;padding:0 1rem;
  border-radius:999px;border:none;font-weight:700;font-size:.82rem;transition:background .15s}
.st-key-lang_wrap button p{margin:0;font-weight:700}
.st-key-lang_wrap button[kind="secondary"]{background:transparent;color:#5E6C84}
.st-key-lang_wrap button[kind="secondary"]:hover{background:#EAF0FF;color:#1F4FD6}
.st-key-lang_wrap button[kind="primary"]{background:#2F6BFF;color:#fff}
.st-key-lang_wrap button::before{content:"";flex:none;width:22px;height:15px;border-radius:3px;background-size:cover;
  background-position:center;box-shadow:0 0 0 1px rgba(0,0,0,.15)}
.st-key-lang_id button::before{background-image:url("__ID__")}
.st-key-lang_en button::before{background-image:url("__EN__")}
</style>
""".replace("__ID__", _svg_uri(_FLAG_ID)).replace("__EN__", _svg_uri(_FLAG_EN))


def tombol_bahasa():
    """Tombol bahasa berbendera [ID] | [EN] di kanan atas."""
    aktif = get_lang()
    with st.container(key="lang_wrap"):
        st.markdown(" ".join(LANG_CSS.split()), unsafe_allow_html=True)
        kolom_id, kolom_en = st.columns(2, gap="small")
        with kolom_id.container(key="lang_id"):
            st.button("ID", key="lang_btn_id", type="primary" if aktif == "id" else "secondary",
                      on_click=set_lang, args=("id",))
        with kolom_en.container(key="lang_en"):
            st.button("EN", key="lang_btn_en", type="primary" if aktif == "en" else "secondary",
                      on_click=set_lang, args=("en",))


# ==============================================================================
# HEADER
# ==============================================================================
def _header_css() -> str:
    filter_logo = "filter:hue-rotate(78deg) saturate(1.25);" if LOGO_BIRU else ""
    return f"""
<style>
.block-container,[data-testid="stMainBlockContainer"]{{padding-top:1rem!important;padding-left:2.2rem!important;padding-right:2.2rem!important}}
.brand{{display:flex;align-items:center;gap:1rem;margin:0 0 .9rem;padding:0;background:none;border:none;box-shadow:none}}
.brand img{{width:{LOGO_UKURAN}px;height:{LOGO_UKURAN}px;object-fit:contain;background:transparent;{filter_logo}}}
.brand .nm{{font:800 2rem/1 {FONT};color:#0B1B3A;letter-spacing:-.025em}}
.brand .nm span{{color:#2F6BFF}}
.brand .tg{{margin-top:.45rem;font:600 .7rem/1 {FONT};letter-spacing:.16em;text-transform:uppercase;color:#5E6C84}}
@media(max-width:640px){{.brand .nm{{font-size:1.5rem}}.brand .tg{{font-size:.58rem;letter-spacing:.1em}}}}
</style>
"""


def tampilkan_header():
    """Logo + nama brand (kiri) dan tombol bahasa (kanan). Dipanggil sekali sebelum st.tabs()."""
    kiri, kanan = st.columns([4, 1], vertical_alignment="center")
    with kiri:
        st.markdown(
            _header_css()
            + f'<div class="brand">{logo_img_tag()}<div>{_nama_brand_html()}'
            + f'<div class="tg">{t("brand.tagline")}</div></div></div>',
            unsafe_allow_html=True,
        )
    with kanan:
        tombol_bahasa()


# ==============================================================================
# SPLASH SCREEN
# ==============================================================================
SPLASH_CSS = """
<style>
.sp{position:fixed;inset:0;z-index:2147483000;display:flex;flex-direction:column;align-items:center;justify-content:center;
  background:radial-gradient(circle at 18% 14%,#D9E5FF 0,transparent 46%),radial-gradient(circle at 86% 92%,#C6D8FF 0,transparent 46%),#F6F9FF;
  animation:sp-out .7s ease __D__s forwards}
.sp::before{content:"";position:absolute;right:-130px;top:-130px;width:390px;height:390px;border-radius:50%;border:46px solid rgba(47,107,255,.07)}
.sp::after{content:"";position:absolute;left:-70px;bottom:-70px;width:230px;height:230px;border-radius:62px;background:rgba(47,107,255,.07);transform:rotate(18deg)}
.sp img{position:relative;width:130px;height:130px;object-fit:contain;animation:sp-pop .9s cubic-bezier(.2,.8,.2,1) both}
.sp .nm{position:relative;margin-top:1.3rem;font:800 2.5rem/1 __FONT__;color:#0B1B3A;letter-spacing:-.025em;animation:sp-up .8s .2s both}
.sp .nm span{color:#2F6BFF}
.sp .tg{position:relative;margin-top:.7rem;font:600 .72rem/1 __FONT__;letter-spacing:.2em;
  text-transform:uppercase;color:#5E6C84;animation:sp-up .8s .35s both}
.sp .bar{position:relative;width:min(260px,60vw);height:4px;border-radius:99px;background:#DCE5FA;margin-top:2.3rem;overflow:hidden;
  animation:sp-up .6s .5s both}
.sp .bar i{display:block;height:100%;width:0;border-radius:99px;background:#2F6BFF;animation:sp-fill __B__s .5s cubic-bezier(.4,0,.2,1) forwards}
.sp .ld{position:relative;margin-top:.8rem;font:500 .78rem system-ui,sans-serif;color:#5E6C84;animation:sp-up .6s .6s both}
@keyframes sp-pop{from{opacity:0;transform:scale(.7)}to{opacity:1;transform:scale(1)}}
@keyframes sp-up{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:none}}
@keyframes sp-fill{to{width:100%}}
@keyframes sp-out{to{opacity:0;visibility:hidden}}
@media (prefers-reduced-motion:reduce){.sp,.sp *{animation-duration:.01s!important}}
</style>
"""


def tampilkan_splash():
    """Layar pembuka (logo, nama, progress bar); tampil sekali per sesi lalu memudar otomatis."""
    if not TAMPILKAN_SPLASH or st.session_state.get("_splash_done"):
        return
    st.session_state["_splash_done"] = True
    css = (SPLASH_CSS.replace("__FONT__", FONT)
           .replace("__D__", str(DURASI_SPLASH))
           .replace("__B__", str(max(DURASI_SPLASH - 0.6, 0.8))))
    st.markdown(
        css
        + f'<div class="sp">{logo_img_tag()}{_nama_brand_html()}'
        + f'<div class="tg">{t("brand.tagline")}</div><div class="bar"><i></i></div>'
        + f'<div class="ld">{t("splash.loading")}</div></div>',
        unsafe_allow_html=True,
    )