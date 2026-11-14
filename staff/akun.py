"""Halaman akun: My Account (semua staf), Manage Staff (khusus admin), dan popup logout."""
import pandas as pd
import streamlit as st

from components.kamus_bahasa import get_lang
from staff.auth import (
    USER_TABLE,
    buat_password_sementara,
    cek_password_user,
    hapus_sesi_user,
    hash_password,
    supabase,
    ubah_password_db,
)

MIN_PANJANG_PASSWORD = 8
ROLES = ["dokter", "admin"]
KOLOM_DAFTAR_STAF = ["username", "nama_lengkap", "role", "spesialisasi", "no_str", "is_active", "last_login"]

TXT = {
    "id": {
        "nav.patients": "Pasien & MRI", "nav.account": "Akun Saya", "nav.staff": "Kelola Staf",
        "role.admin": "Administrator", "role.dokter": "Dokter",
        "acc.title": "Akun Saya", "acc.profile": "Profil",
        "acc.username": "Username", "acc.role": "Peran", "acc.name": "Nama lengkap",
        "acc.spec": "Spesialisasi", "acc.str": "No. STR (opsional)",
        "acc.save": "Simpan profil", "acc.saved": "Profil berhasil diperbarui.",
        "pw.title": "Ubah password", "pw.rule": "Minimal 8 karakter dan berbeda dari password lama.",
        "pw.current": "Password saat ini", "pw.new": "Password baru", "pw.confirm": "Konfirmasi password baru",
        "pw.btn": "Ubah password", "pw.wrong": "Password saat ini salah.",
        "pw.short": "Password baru minimal 8 karakter.", "pw.mismatch": "Konfirmasi password tidak cocok.",
        "pw.same": "Password baru harus berbeda dari password lama.", "pw.ok": "Password berhasil diubah.",
        "pw.force": "Demi keamanan, ganti password sementara Anda sebelum melanjutkan.",
        "stf.title": "Kelola Staf Medis", "stf.only": "Halaman ini khusus administrator.",
        "stf.list": "Daftar staf", "stf.add": "Tambah staf baru",
        "stf.username": "Username", "stf.name": "Nama lengkap", "stf.role": "Peran",
        "stf.temp": "Password sementara", "stf.create": "Buat akun",
        "stf.fill": "Username, nama lengkap, dan password sementara wajib diisi.",
        "stf.exists": "Username sudah dipakai.",
        "stf.created": "Akun {u} dibuat. Staf wajib mengganti password saat login pertama.",
        "stf.edit": "Ubah atau nonaktifkan staf", "stf.pick": "Pilih staf",
        "stf.active": "Akun aktif", "stf.save": "Simpan perubahan", "stf.saved": "Perubahan disimpan.",
        "stf.reset": "Reset password", "stf.resetok": "Password sementara untuk {u}:",
        "stf.once": "Catat sekarang; password ini hanya ditampilkan sekali.",
        "stf.self": "Anda tidak dapat mengubah peran atau menonaktifkan akun Anda sendiri di sini.",
        "stf.err": "Terjadi kesalahan: {e}",
        "logout.title": "Konfirmasi Keluar",
        "logout.q": "Apakah Anda yakin ingin keluar?",
        "logout.note": "Pastikan data pasien dan hasil pemindaian sudah disimpan. Data yang belum disimpan akan hilang.",
        "logout.yes": "Ya, keluar", "logout.no": "Batal",
        "logout.done": "Anda telah keluar dari akun.",
    },
    "en": {
        "nav.patients": "Patients & MRI", "nav.account": "My Account", "nav.staff": "Manage Staff",
        "role.admin": "Administrator", "role.dokter": "Physician",
        "acc.title": "My Account", "acc.profile": "Profile",
        "acc.username": "Username", "acc.role": "Role", "acc.name": "Full name",
        "acc.spec": "Specialization", "acc.str": "License no. (optional)",
        "acc.save": "Save profile", "acc.saved": "Profile updated.",
        "pw.title": "Change password", "pw.rule": "At least 8 characters and different from the old password.",
        "pw.current": "Current password", "pw.new": "New password", "pw.confirm": "Confirm new password",
        "pw.btn": "Change password", "pw.wrong": "Current password is incorrect.",
        "pw.short": "New password must be at least 8 characters.", "pw.mismatch": "Password confirmation does not match.",
        "pw.same": "New password must be different from the old one.", "pw.ok": "Password changed.",
        "pw.force": "For security, replace your temporary password before continuing.",
        "stf.title": "Manage Medical Staff", "stf.only": "This page is for administrators only.",
        "stf.list": "Staff list", "stf.add": "Add new staff",
        "stf.username": "Username", "stf.name": "Full name", "stf.role": "Role",
        "stf.temp": "Temporary password", "stf.create": "Create account",
        "stf.fill": "Username, full name and temporary password are required.",
        "stf.exists": "That username is already taken.",
        "stf.created": "Account {u} created. The staff member must change the password at first login.",
        "stf.edit": "Edit or deactivate staff", "stf.pick": "Select staff",
        "stf.active": "Account active", "stf.save": "Save changes", "stf.saved": "Changes saved.",
        "stf.reset": "Reset password", "stf.resetok": "Temporary password for {u}:",
        "stf.once": "Note it down now; this password is shown only once.",
        "stf.self": "You can't change your own role or deactivate your own account here.",
        "stf.err": "An error occurred: {e}",
        "logout.title": "Confirm Logout",
        "logout.q": "Are you sure you want to log out?",
        "logout.note": "Make sure patient data and scan results are saved. Unsaved data will be lost.",
        "logout.yes": "Yes, log out", "logout.no": "Cancel",
        "logout.done": "You have been logged out.",
    },
}

DIALOG_CSS = """
<style>
div[data-testid="stDialog"] div[role="dialog"]{border-radius:22px;box-shadow:0 30px 70px -30px rgba(11,27,58,.55)}
.lo-wrap{text-align:center;padding:.4rem .5rem .8rem}
.lo-ic{width:64px;height:64px;border-radius:50%;margin:0 auto 1rem;background:#FDECEC;display:flex;align-items:center;justify-content:center}
.lo-ic svg{width:30px;height:30px;stroke:#D92D2D;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.lo-q{font-weight:800;font-size:1.2rem;color:#0B1B3A;margin-bottom:.5rem}
.lo-n{color:#5E6C84;font-size:.92rem;line-height:1.6;margin:0}
</style>
"""
IKON_LOGOUT = '<svg viewBox="0 0 24 24"><path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.8 0"/></svg>'


# ==============================================================================
# BANTUAN
# ==============================================================================
def L(key: str, **kw) -> str:
    """Teks halaman akun dalam bahasa aktif (cadangan: bahasa Indonesia)."""
    teks = TXT.get(get_lang(), {}).get(key) or TXT["id"].get(key, key)
    return teks.format(**kw) if kw else teks


def _role_normal(role) -> str:
    """Peran dalam huruf kecil; nilai yang tidak dikenal dianggap 'dokter'."""
    role = (role or "dokter").lower()
    return role if role in ROLES else "dokter"


def _akun_saya() -> dict:
    """Baris akun milik pengguna yang sedang login (kosong bila tidak ditemukan)."""
    username = st.session_state.get("current_username", "")
    r = supabase.table(USER_TABLE).select("*").eq("username", username).limit(1).execute()
    return r.data[0] if r.data else {}


def _tampilkan_password_sementara(pesan_sukses: str, password: str):
    st.success(pesan_sukses)
    st.code(password)
    st.caption(L("stf.once"))


# ==============================================================================
# GANTI PASSWORD (di "Akun Saya" dan sebagai layar wajib setelah reset)
# ==============================================================================
def tampilkan_ganti_password(wajib: bool = False):
    """Form ganti password; `wajib=True` dipakai setelah login dengan password sementara."""
    if wajib:
        st.warning(L("pw.force"))
    st.markdown(f"#### {L('pw.title')}")
    st.caption(L("pw.rule"))
    with st.form("form_ganti_pw", clear_on_submit=True):
        lama = st.text_input(L("pw.current"), type="password")
        baru = st.text_input(L("pw.new"), type="password")
        ulang = st.text_input(L("pw.confirm"), type="password")
        kirim = st.form_submit_button(L("pw.btn"), type="primary")
    if not kirim:
        return

    try:
        user = _akun_saya()
        if not user or not cek_password_user(user, lama):
            st.error(L("pw.wrong"))
        elif len(baru) < MIN_PANJANG_PASSWORD:
            st.error(L("pw.short"))
        elif baru != ulang:
            st.error(L("pw.mismatch"))
        elif baru == lama:
            st.error(L("pw.same"))
        else:
            ubah_password_db(st.session_state["current_username"], baru, wajib_ganti=False)
            st.session_state["must_change_password"] = False
            st.success(L("pw.ok"))
            if wajib:
                st.rerun()
    except Exception as e:
        st.error(L("stf.err", e=e))


# ==============================================================================
# AKUN SAYA (semua staf)
# ==============================================================================
def tampilkan_akun_saya():
    """Profil pengguna yang sedang login dan form ganti password."""
    st.markdown(f"### {L('acc.title')}")
    try:
        user = _akun_saya()
    except Exception as e:
        st.error(L("stf.err", e=e))
        return

    st.markdown(f"#### {L('acc.profile')}")
    c1, c2 = st.columns(2)
    c1.text_input(L("acc.username"), value=user.get("username", ""), disabled=True)
    c2.text_input(L("acc.role"), value=L(f"role.{_role_normal(user.get('role'))}"), disabled=True)

    with st.form("form_profil"):
        nama = st.text_input(L("acc.name"), value=user.get("nama_lengkap") or "")
        a, b = st.columns(2)
        spesialisasi = a.text_input(L("acc.spec"), value=user.get("spesialisasi") or "")
        no_str = b.text_input(L("acc.str"), value=user.get("no_str") or "")
        if st.form_submit_button(L("acc.save"), type="primary"):
            nama_baru = nama.strip() or user.get("username")
            try:
                supabase.table(USER_TABLE).update({
                    "nama_lengkap": nama_baru,
                    "spesialisasi": spesialisasi.strip(),
                    "no_str": no_str.strip(),
                }).eq("username", user["username"]).execute()
                st.session_state["current_user"] = nama_baru
                st.success(L("acc.saved"))
            except Exception as e:
                st.error(L("stf.err", e=e))

    st.divider()
    tampilkan_ganti_password()


# ==============================================================================
# KELOLA STAF (khusus admin)
# ==============================================================================
def _daftar_staf(data: list):
    st.markdown(f"#### {L('stf.list')}")
    df = pd.DataFrame(data)
    if not df.empty:
        df = df[[k for k in KOLOM_DAFTAR_STAF if k in df.columns]]
    st.dataframe(df, width="stretch", hide_index=True)


def _form_tambah_staf(data: list):
    with st.expander(f"➕ {L('stf.add')}"):
        with st.form("form_tambah_staf", clear_on_submit=True):
            a, b = st.columns(2)
            username = a.text_input(L("stf.username"))
            nama = b.text_input(L("stf.name"))
            c, d = st.columns(2)
            role = c.selectbox(L("stf.role"), ROLES, format_func=lambda r: L(f"role.{r}"))
            spesialisasi = d.text_input(L("acc.spec"))
            password = st.text_input(L("stf.temp"), value=buat_password_sementara())
            if not st.form_submit_button(L("stf.create"), type="primary"):
                return

        username = username.strip()
        if not (username and nama.strip() and password):
            st.warning(L("stf.fill"))
        elif any(x["username"] == username for x in data):
            st.error(L("stf.exists"))
        else:
            try:
                supabase.table(USER_TABLE).insert({
                    "username": username,
                    "nama_lengkap": nama.strip(),
                    "role": role,
                    "spesialisasi": spesialisasi.strip(),
                    "is_active": True,
                    "must_change_password": True,
                    "password_hash": hash_password(password),
                    "password": "",
                }).execute()
                _tampilkan_password_sementara(L("stf.created", u=username), password)
            except Exception as e:
                st.error(L("stf.err", e=e))


def _form_ubah_staf(data: list):
    st.markdown(f"#### {L('stf.edit')}")
    pilih = st.selectbox(L("stf.pick"), [x["username"] for x in data], key="stf_pick")
    staf = next(x for x in data if x["username"] == pilih)
    diri_sendiri = pilih == st.session_state.get("current_username")
    if diri_sendiri:
        st.info(L("stf.self"))       # mencegah admin mengunci dirinya sendiri

    with st.form("form_edit_staf"):
        a, b = st.columns(2)
        nama = a.text_input(L("stf.name"), value=staf.get("nama_lengkap") or "")
        spesialisasi = b.text_input(L("acc.spec"), value=staf.get("spesialisasi") or "")
        c, d = st.columns(2)
        role = c.selectbox(L("stf.role"), ROLES, index=ROLES.index(_role_normal(staf.get("role"))),
                           format_func=lambda r: L(f"role.{r}"), disabled=diri_sendiri)
        aktif = d.checkbox(L("stf.active"), value=staf.get("is_active") is not False, disabled=diri_sendiri)
        simpan = st.form_submit_button(L("stf.save"), type="primary")

    if simpan:
        try:
            perubahan = {"nama_lengkap": nama.strip(), "spesialisasi": spesialisasi.strip()}
            if not diri_sendiri:
                perubahan.update({"role": role, "is_active": aktif})
            supabase.table(USER_TABLE).update(perubahan).eq("username", pilih).execute()
            if not diri_sendiri and not aktif:
                hapus_sesi_user(pilih)       # akun nonaktif langsung keluar dari semua perangkat
            st.success(L("stf.saved"))
            st.rerun()
        except Exception as e:
            st.error(L("stf.err", e=e))

    if st.button(f"🔑 {L('stf.reset')}", key="stf_reset"):
        try:
            sementara = buat_password_sementara()
            ubah_password_db(pilih, sementara, wajib_ganti=True)
            hapus_sesi_user(pilih)           # paksa login ulang dengan password sementara
            _tampilkan_password_sementara(L("stf.resetok", u=pilih), sementara)
        except Exception as e:
            st.error(L("stf.err", e=e))


def tampilkan_kelola_staf():
    """Daftar staf, tambah akun, ubah/nonaktifkan akun, dan reset password."""
    st.markdown(f"### {L('stf.title')}")
    if st.session_state.get("role") != "admin":
        st.warning(L("stf.only"))
        return
    try:
        data = supabase.table(USER_TABLE).select("*").order("username").execute().data or []
    except Exception as e:
        st.error(L("stf.err", e=e))
        return

    _daftar_staf(data)
    _form_tambah_staf(data)
    if data:
        _form_ubah_staf(data)


# ==============================================================================
# POPUP KONFIRMASI LOGOUT
# ==============================================================================
def buka_dialog_logout(logout_fn):
    """Popup 'Yakin ingin keluar?'; `logout_fn` dijalankan bila pengguna menekan Ya."""
    @st.dialog(L("logout.title"), width="small")
    def _dialog():
        st.markdown(
            " ".join(DIALOG_CSS.split())
            + f'<div class="lo-wrap"><div class="lo-ic">{IKON_LOGOUT}</div>'
            + f'<div class="lo-q">{L("logout.q")}</div><p class="lo-n">{L("logout.note")}</p></div>',
            unsafe_allow_html=True,
        )
        batal, ya = st.columns(2)
        if batal.button(L("logout.no"), width="stretch", key="lo_no"):
            st.rerun()                       # menutup popup
        if ya.button(L("logout.yes"), type="primary", width="stretch", key="lo_yes"):
            logout_fn()
            st.session_state["_toast_logout"] = True
            st.rerun()

    _dialog()