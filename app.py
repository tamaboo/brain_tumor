"""NeuroSight – entry point aplikasi Streamlit.

Menyusun header, tiga tab utama (Home & Education, User Guide, Medical Staff Area)
dan chatbot melayang. Logika tiap halaman ada di folder components/, public/ dan staff/.
Jalankan dengan:  python -m streamlit run app.py
"""
import streamlit as st
import streamlit.components.v1 as stc

from components.chatbot import tampilkan_chatbot_floating
from components.header import tampilkan_header, tampilkan_splash
from components.kamus_bahasa import t
from public.edukasi import tampilkan_edukasi
from public.panduan import tampilkan_panduan
from staff.akun import L as LA
from staff.akun import (
    buka_dialog_logout,
    tampilkan_akun_saya,
    tampilkan_ganti_password,
    tampilkan_kelola_staf,
)
from staff.auth import (
    init_auth_state,
    login_user,
    logout_user,
    pulihkan_sesi,
    sinkronkan_cookie,
)
from staff.login_ui import tampilkan_login
from staff.manajemen_pasien import tampilkan_manajemen_pasien

# ==============================================================================
# 1. KONFIGURASI HALAMAN (harus menjadi perintah Streamlit pertama)
# ==============================================================================
st.set_page_config(
    page_title="NeuroSight | Brain Tumor Diagnostics (XAI)",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Menyembunyikan sidebar & menu bawaan, merapikan tab, serta mempertegas form dan input
GLOBAL_CSS = """
<style>
    [data-testid="collapsedControl"] {display: none;}
    #MainMenu {visibility: hidden;}
    header {visibility: hidden;}

    .stTabs [data-baseweb="tab-list"] {display: flex; justify-content: center; gap: 24px;}
    .stTabs [data-baseweb="tab"] {font-size: 18px; font-weight: 600;}

    [data-testid="stForm"], [data-testid="stDataEditor"] {
        border: 2px solid #A0AAB5 !important;
        border-radius: 10px !important;
        background-color: rgba(255, 255, 255, 0.95) !important;
        box-shadow: 0 4px 6px rgba(0, 0, 0, 0.05);
    }
    /* Border di pembungkus (bukan di <input>) agar tidak ada garis ganda */
    .stTextInput div[data-baseweb="input"], .stNumberInput div[data-baseweb="input"] {
        border: 1px solid #7B8A9B !important;
        border-radius: 8px !important;
        background-color: #ffffff !important;
    }
    .stTextInput div[data-baseweb="input"] *, .stNumberInput div[data-baseweb="input"] * {
        border: none !important;
        background-color: transparent !important;
    }
    .stTextInput input, .stNumberInput input {color: #1E1E1E !important;}
    div[data-baseweb="select"] > div {
        border: 1px solid #7B8A9B !important;
        background-color: #ffffff !important;
    }
</style>
"""

# Setelah login, tab Medical Staff Area tetap terbuka walaupun halaman dimuat ulang
TAB_KEEPER_JS = """
<script>
    const tabs = window.parent.document.querySelectorAll('button[data-baseweb="tab"]');
    if (tabs.length >= 3 && sessionStorage.getItem("stay_in_medic") === "true") {
        tabs[2].click();
    }
    if (tabs.length >= 3) {
        tabs[0].onclick = () => sessionStorage.setItem("stay_in_medic", "false");
        tabs[1].onclick = () => sessionStorage.setItem("stay_in_medic", "false");
        tabs[2].onclick = () => sessionStorage.setItem("stay_in_medic", "true");
    }
</script>
"""


# ==============================================================================
# 2. AREA TENAGA MEDIS
# ==============================================================================
def nama_tampilan(role: str) -> str:
    """Nama pengguna untuk bar status; dokter diberi awalan 'Dr.' bila belum ada."""
    nama = st.session_state.get("current_user", "") or "Admin"
    if role != "admin" and not nama.lower().startswith("dr"):
        nama = f"Dr. {nama}"
    return nama


@st.fragment
def render_area_medis():
    """Form login bila belum masuk; bila sudah, bar status dan sub-tab sesuai peran."""
    if not st.session_state.get("logged_in", False):
        tampilkan_login(login_user)
        return

    role = st.session_state.get("role", "dokter")
    is_admin = role == "admin"
    label_role = LA("role." + (role if role in ("admin", "dokter") else "dokter"))

    col_info, col_logout = st.columns([4, 1])
    with col_info:
        st.success(f"{t('app.connected')}: **{nama_tampilan(role)}** · {label_role}")
    with col_logout:
        if st.button(t("app.logout"), width="stretch", type="primary"):
            buka_dialog_logout(logout_user)

    st.divider()

    # Akun dengan password sementara wajib menggantinya sebelum memakai fitur lain
    if st.session_state.get("must_change_password"):
        tampilkan_ganti_password(wajib=True)
        return

    labels = [LA("nav.patients"), LA("nav.account")] + ([LA("nav.staff")] if is_admin else [])
    sub_tabs = st.tabs(labels)
    with sub_tabs[0]:
        tampilkan_manajemen_pasien()
    with sub_tabs[1]:
        tampilkan_akun_saya()
    if is_admin:
        with sub_tabs[2]:
            tampilkan_kelola_staf()


# ==============================================================================
# 3. SUSUNAN HALAMAN
# ==============================================================================
st.markdown(GLOBAL_CSS, unsafe_allow_html=True)

# Proses latar belakang (sesi login, cookie) dan header dalam satu container tetap
with st.container():
    tampilkan_splash()
    init_auth_state()
    pulihkan_sesi()
    sinkronkan_cookie()

    if st.query_params.get("diag") == "1":                # diagnosis login: buka URL dengan ?diag=1
        st.info(f"🔍 Diagnosis sesi: {st.session_state.get('_sesi_diag', '-')}")
    if st.session_state.get("_sesi_err"):
        st.warning(t("auth.session_warn", e=st.session_state.pop("_sesi_err")))
    if st.session_state.pop("_toast_logout", False):
        st.toast(LA("logout.done"), icon="👋")

    tampilkan_header()

tab_edukasi, tab_panduan, tab_medis = st.tabs([t("tab.home"), t("tab.guide"), t("tab.medic")])

with tab_edukasi:
    tampilkan_edukasi()
with tab_panduan:
    tampilkan_panduan()
with tab_medis:
    render_area_medis()

tampilkan_chatbot_floating()

if st.session_state.get("logged_in", False):
    stc.html(TAB_KEEPER_JS, height=0, width=0)