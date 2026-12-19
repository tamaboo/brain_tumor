"""Autentikasi tenaga medis: hash password, login/logout, dan sesi yang bertahan saat refresh.

Sesi disimpan di dua tempat: token acak dikirim ke cookie browser, sedangkan database
(tabel admin_sessions) hanya menyimpan hash SHA-256 dari token tersebut.
Modul ini juga menyediakan klien Supabase yang dipakai bersama oleh modul staff lain.
"""
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

import streamlit as st
import streamlit.components.v2 as stc2
from supabase import Client, create_client

from components.kamus_bahasa import t

# ==============================================================================
# PENGATURAN
# ==============================================================================
SESSION_JAM = 8                      # lama login diingat (jam), mis. satu shift kerja
COOKIE = "ns_session"                # nama cookie di browser
SESSION_TABLE = "admin_sessions"
USER_TABLE = "admin_users"
PBKDF2_ITERASI = 200_000
HURUF_PASSWORD = "ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789"   # tanpa O/0 dan l/1


@st.cache_resource
def init_supabase() -> Client:
    """Klien Supabase dari kredensial di .streamlit/secrets.toml (dibuat sekali per server)."""
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


supabase = init_supabase()


# ==============================================================================
# PASSWORD (PBKDF2-SHA256, library standar Python)
# ==============================================================================
def hash_password(pw: str) -> str:
    """Hash dengan salt acak; format: pbkdf2$iterasi$salt$hash."""
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, PBKDF2_ITERASI)
    return f"pbkdf2${PBKDF2_ITERASI}${salt.hex()}${dk.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    """Mencocokkan password dengan hash tersimpan (perbandingan waktu-konstan)."""
    try:
        _, iterasi, salt, h = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), int(iterasi))
        return hmac.compare_digest(dk.hex(), h)
    except Exception:
        return False


def buat_password_sementara(n: int = 10) -> str:
    """Password acak untuk akun baru atau reset password."""
    return "".join(secrets.choice(HURUF_PASSWORD) for _ in range(n))


def ubah_password_db(username: str, password_baru: str, wajib_ganti: bool = False):
    """Menyimpan password baru sebagai hash dan mengosongkan kolom password teks biasa."""
    supabase.table(USER_TABLE).update({
        "password_hash": hash_password(password_baru),
        "password": "",
        "must_change_password": wajib_ganti,
    }).eq("username", username).execute()


def cek_password_user(user: dict, password: str) -> bool:
    """Mencocokkan password; akun lama tanpa hash dicocokkan dengan kolom password lama."""
    if user.get("password_hash"):
        return verify_password(password, user["password_hash"])
    plain = user.get("password") or ""
    return bool(plain) and hmac.compare_digest(plain.encode("utf-8"), password.encode("utf-8"))


# ==============================================================================
# SESI LOGIN YANG BERTAHAN SAAT REFRESH
# ==============================================================================
def _hash_token(tok: str) -> str:
    return hashlib.sha256(tok.encode("utf-8")).hexdigest()


def _terapkan_sesi(u: dict):
    """Mengisi session_state Streamlit dari baris akun."""
    username = u["username"]
    st.session_state["logged_in"] = True
    st.session_state["current_user"] = u.get("nama_lengkap") or username
    st.session_state["current_username"] = username
    st.session_state["role"] = (u.get("role") or "dokter").lower()
    st.session_state["must_change_password"] = bool(u.get("must_change_password"))


def buat_sesi(username: str):
    """Setelah login berhasil: hash token disimpan di database, token asli dikirim ke cookie."""
    try:
        tok = secrets.token_urlsafe(32)
        sekarang = datetime.now(timezone.utc)
        supabase.table(SESSION_TABLE).delete().lt("expires_at", sekarang.isoformat()).execute()
        supabase.table(SESSION_TABLE).insert({
            "token_hash": _hash_token(tok),
            "username": username,
            "expires_at": (sekarang + timedelta(hours=SESSION_JAM)).isoformat(),
        }).execute()
        st.session_state["_tok"] = tok
        st.session_state["_new_cookie"] = tok
    except Exception as e:
        # Login tetap berhasil, hanya tidak bertahan saat halaman dimuat ulang
        st.session_state["_sesi_err"] = str(e)


def _diag(teks: str):
    """Alasan login tidak dipulihkan. Tampil di layar bila URL diberi ?diag=1 (tanpa token atau kunci)."""
    st.session_state["_sesi_diag"] = teks


# Komponen browser untuk cookie sesi.
# Streamlit Community Cloud menyaring cookie buatan aplikasi sebelum sampai ke server, sehingga
# st.context.cookies selalu kosong di sana. Komponen ini membaca cookie langsung di browser lalu
# mengirim token ke Python, dan juga menulis atau menghapus cookie saat login/logout.
_JS_SESI = """
export default function(component) {
  const { data, setStateValue } = component;
  const nama = data.nama, aksi = data.aksi || {};
  const sec = location.protocol === 'https:' ? '; Secure' : '';
  if (aksi.set) {
    document.cookie = nama + '=' + aksi.set + '; path=/; max-age=' + aksi.max_age + '; SameSite=Lax' + sec;
  }
  if (aksi.clear) {
    document.cookie = nama + '=; path=/; max-age=0; SameSite=Lax' + sec;
  }
  const isi = document.cookie.split('; ').find((c) => c.startsWith(nama + '='));
  setStateValue('token', isi ? decodeURIComponent(isi.slice(nama.length + 1)) : '');
}
"""
_komponen_sesi = stc2.component("ns_sesi_cookie", js=_JS_SESI)


def sinkronkan_cookie() -> str | None:
    """Dipanggil di awal app.py setiap run.

    Menulis cookie baru (setelah login) atau menghapusnya (setelah logout), lalu mengembalikan
    token yang tersimpan di browser: string token, '' bila tidak ada, None bila browser belum melapor.
    """
    aksi = {}
    tok_baru = st.session_state.pop("_new_cookie", None)
    if tok_baru:
        aksi = {"set": tok_baru, "max_age": SESSION_JAM * 3600}
    if st.session_state.pop("_clear_cookie", False):
        aksi = {"clear": True}
    hasil = _komponen_sesi(key="ns_sesi_cookie", data={"nama": COOKIE, "aksi": aksi},
                           default={"token": None}, on_token_change=lambda: None, height=0)
    return hasil.token


def sesi_sedang_dicek() -> bool:
    """True selama browser belum melaporkan cookie (sepersekian detik setelah halaman dibuka)."""
    return not st.session_state.get("_sesi_dicek") and not st.session_state.get("_lewati_cek_sesi")


def pulihkan_sesi(tok_browser: str | None = None):
    """Memulihkan login dari cookie sesi. Hanya dicoba sekali per sesi browser (per refresh)."""
    if st.session_state.get("logged_in"):
        _diag("Sudah login di sesi ini (tidak perlu dipulihkan).")
        st.session_state["_sesi_dicek"] = True
        return
    if st.session_state.get("_sesi_dicek"):
        return                                       # sudah dicek; setelah logout jangan login otomatis lagi

    tok = None
    try:
        tok = st.context.cookies.get(COOKIE)         # bekerja di localhost
    except Exception:
        pass
    if not tok:
        if tok_browser is None:
            _diag("Menunggu browser mengirim cookie...")
            return                                   # dicek lagi saat komponen melapor
        tok = tok_browser                            # bekerja di Streamlit Community Cloud
    st.session_state["_sesi_dicek"] = True
    if not tok:
        _diag(f"Tidak ada cookie '{COOKIE}' di browser (belum login atau sudah logout).")
        return
    try:
        r = supabase.table(SESSION_TABLE).select("*").eq("token_hash", _hash_token(tok)).limit(1).execute()
        if not r.data:
            _diag(f"Cookie ada, tetapi token tidak ditemukan di tabel {SESSION_TABLE} "
                  "(sudah logout, kedaluwarsa, atau SELECT ditolak RLS).")
            return
        sesi = r.data[0]
        kedaluwarsa = datetime.fromisoformat(str(sesi["expires_at"]).replace("Z", "+00:00"))
        if kedaluwarsa < datetime.now(timezone.utc):
            supabase.table(SESSION_TABLE).delete().eq("token_hash", sesi["token_hash"]).execute()
            _diag("Sesi sudah kedaluwarsa.")
            return
        ur = supabase.table(USER_TABLE).select("*").eq("username", sesi["username"]).limit(1).execute()
        if not ur.data or ur.data[0].get("is_active") is False:
            _diag("Akun tidak ditemukan atau dinonaktifkan.")
            return
        _terapkan_sesi(ur.data[0])
        st.session_state["_tok"] = tok
        _diag("Login berhasil dipulihkan dari cookie.")
    except Exception as e:
        _diag(f"Gagal membaca sesi dari database: {type(e).__name__}: {e}")
        st.session_state["_sesi_err"] = str(e)


def hapus_sesi_user(username: str):
    """Memutus semua sesi milik satu akun (saat admin me-reset password atau menonaktifkan akun)."""
    try:
        supabase.table(SESSION_TABLE).delete().eq("username", username).execute()
    except Exception:
        pass


# ==============================================================================
# LOGIN / LOGOUT
# ==============================================================================
def init_auth_state():
    """Nilai awal session_state untuk pengguna yang belum login."""
    defaults = {
        "logged_in": False,
        "current_user": "",          # nama lengkap
        "current_username": "",      # username (kunci akun)
        "role": "dokter",
        "must_change_password": False,
    }
    for kunci, nilai in defaults.items():
        st.session_state.setdefault(kunci, nilai)


def login_user(username: str, password: str) -> bool:
    """Memeriksa kredensial; bila benar, membuat sesi dan mengembalikan True."""
    try:
        resp = supabase.table(USER_TABLE).select("*").eq("username", username).limit(1).execute()
        if not resp.data:
            return False
        user = resp.data[0]
        if user.get("is_active") is False:           # akun dinonaktifkan diperlakukan sebagai gagal login
            return False
        if not cek_password_user(user, password):
            return False

        # Akun lama dengan password teks biasa otomatis ditingkatkan menjadi hash
        if not user.get("password_hash"):
            try:
                ubah_password_db(username, password, wajib_ganti=bool(user.get("must_change_password")))
            except Exception:
                pass

        _terapkan_sesi(user)
        buat_sesi(username)

        try:
            supabase.table(USER_TABLE).update(
                {"last_login": datetime.now(timezone.utc).isoformat()}
            ).eq("username", username).execute()
        except Exception:
            pass
        return True
    except Exception as e:
        st.error(t("auth.dberr", e=e))
        return False


def logout_user():
    """Menghapus sesi di database, meminta cookie dihapus, dan mengosongkan session_state."""
    tok = st.session_state.get("_tok")
    if not tok:
        try:
            tok = st.context.cookies.get(COOKIE)
        except Exception:
            tok = None
    if tok:
        try:
            supabase.table(SESSION_TABLE).delete().eq("token_hash", _hash_token(tok)).execute()
        except Exception:
            pass
    st.session_state["_clear_cookie"] = True
    st.session_state.pop("_tok", None)
    st.session_state.update({
        "logged_in": False,
        "current_user": "",
        "current_username": "",
        "role": "dokter",
        "must_change_password": False,
    })