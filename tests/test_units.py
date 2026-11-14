"""
Unit tests for the brain tumor web application (thesis Section 4.7.2, Table 4.7).

Run from the project root (the folder that contains app.py):
    py -3.11 tests/test_units.py

The tests need no browser, database, internet connection or trained model:
Streamlit, Supabase, TensorFlow and the language dictionary are replaced by stubs,
and all images are generated synthetically.

Result codes
    PASS  the unit behaves as expected
    FAIL  the unit does not behave as expected (or the test raised an error)
    SKIP  the test could not be carried out (reason shown); it is NOT counted as passed
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from PIL import Image

# =============================================================================
# 1. Paths
# =============================================================================
HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("PROJECT", HERE.parent))
sys.path.insert(0, str(ROOT))          # required so that the 'admin' package can be imported


def find(*candidates: str) -> Path:
    for rel in candidates:
        if (ROOT / rel).exists():
            return ROOT / rel
    raise FileNotFoundError(candidates[0])


AUTH_PATH = find("admin/auth.py", "auth.py")
PASIEN_PATH = find("admin/manajemen_pasien.py", "manajemen_pasien.py")

# Notebook of the final (leakage-free) experiment; the old notebook is used only as a fallback
NOTEBOOK_NAMES = ["Klasifikasi_Tumor_Otak_EfficientNetB2_LeakageFree.ipynb",
                  "Optimasi_Klasifikasi_Tumor_Otak_Rapi.ipynb"]
NOTEBOOK = next((base / name for name in NOTEBOOK_NAMES for base in (ROOT, ROOT / "notebooks", ROOT.parent)
                 if (base / name).exists()), None)

# =============================================================================
# 2. Stubs for external libraries and services
# =============================================================================
class SessionState(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class AnyCookie(dict):
    """Browser cookies in which every cookie name returns the same value (or nothing)."""

    def __init__(self, value=None):
        super().__init__()
        self.value = value

    def get(self, key, default=None):
        return self.value if self.value is not None else default

    def __getitem__(self, key):
        if self.value is None:
            raise KeyError(key)
        return self.value

    def __contains__(self, key):
        return self.value is not None


class Context:
    cookies = AnyCookie()


# --- Streamlit
st = types.ModuleType("streamlit")
st.cache_resource = lambda f=None, **k: f if f else (lambda g: g)
st.cache_data = st.cache_resource
st.fragment = lambda f=None, **k: f if f else (lambda g: g)
st.secrets = {"SUPABASE_URL": "x", "SUPABASE_KEY": "y"}
st.session_state = SessionState()
st.context = Context()
for name in ("error", "warning", "info", "success", "toast", "rerun", "write", "markdown"):
    setattr(st, name, lambda *a, **k: None)
sys.modules["streamlit"] = st

COOKIE_JS = []
v1 = types.ModuleType("streamlit.components.v1")
v1.html = lambda s, height=0, **k: COOKIE_JS.append(s)
components = types.ModuleType("streamlit.components")
components.v1 = v1
st.components = components
sys.modules["streamlit.components"] = components
sys.modules["streamlit.components.v1"] = v1

# --- TensorFlow / Keras (the model is not part of the unit tests)
sys.modules["tensorflow"] = types.ModuleType("tensorflow")
keras_models = types.ModuleType("keras.models")
keras_models.load_model = lambda p, **k: None
keras_models.Model = object
sys.modules["keras"] = types.ModuleType("keras")
sys.modules["keras.models"] = keras_models
sys.modules.setdefault("pandas", types.ModuleType("pandas"))

# --- Language dictionary of the application
kamus = types.ModuleType("navbar.kamus_bahasa")
kamus.t = lambda key, **kw: key
kamus.get_lang = lambda: "en"
sys.modules["navbar"] = types.ModuleType("navbar")
sys.modules["navbar.kamus_bahasa"] = kamus

# --- Supabase (in-memory tables)
DB = {"admin_users": [], "admin_sessions": []}


class Query:
    def __init__(self, table):
        self.table, self.filters, self.op, self.payload = table, [], "select", None

    def select(self, *_a, **_k): self.op = "select"; return self
    def insert(self, row): self.op, self.payload = "insert", row; return self
    def update(self, row): self.op, self.payload = "update", row; return self
    def delete(self): self.op = "delete"; return self
    def eq(self, k, v): self.filters.append(lambda r: r.get(k) == v); return self
    def lt(self, k, v): self.filters.append(lambda r: str(r.get(k)) < str(v)); return self
    def gt(self, k, v): self.filters.append(lambda r: str(r.get(k)) > str(v)); return self
    def limit(self, _n): return self
    def order(self, *_a, **_k): return self

    def execute(self):
        rows = DB.setdefault(self.table, [])
        match = [r for r in rows if all(f(r) for f in self.filters)]
        if self.op == "insert":
            new_rows = self.payload if isinstance(self.payload, list) else [self.payload]
            rows.extend(dict(r) for r in new_rows)
            return types.SimpleNamespace(data=new_rows)
        if self.op == "update":
            for r in match:
                r.update(self.payload)
            return types.SimpleNamespace(data=match)
        if self.op == "delete":
            DB[self.table] = [r for r in rows if r not in match]
            return types.SimpleNamespace(data=match)
        return types.SimpleNamespace(data=[dict(r) for r in match])


class SupabaseClient:
    def table(self, name): return Query(name)


supabase = types.ModuleType("supabase")
supabase.create_client = lambda *a, **k: SupabaseClient()
supabase.Client = object
sys.modules["supabase"] = supabase

# =============================================================================
# 3. Modules under test
# =============================================================================
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


AUTH = load("auth_mod", AUTH_PATH)
PAS = load("pasien_mod", PASIEN_PATH)

# =============================================================================
# 4. Test helpers and synthetic images
# =============================================================================
class Skip(Exception):
    """Raised when a test cannot be carried out."""


class UploadedFile(io.BytesIO):
    def __init__(self, data, size=None):
        super().__init__(data)
        self.size = size if size is not None else len(data)


def encode(arr, fmt="JPEG"):
    buf = io.BytesIO()
    Image.fromarray(np.asarray(arr).astype(np.uint8)).save(buf, fmt)
    return buf.getvalue()


def validate(data, size=None):
    _img, error, _warning = PAS.validasi_file(UploadedFile(data, size))
    return error


yy, xx = np.mgrid[0:300, 0:300]
rr = np.hypot(yy - 150, xx - 150)
mri = np.clip(200 - rr * 1.3, 0, 255)
mri += np.random.RandomState(0).normal(0, 6, mri.shape) * (rr < 110)
MRI_LIKE = np.stack([mri] * 3, -1)                                  # bright head on a dark background
PHOTO = np.random.RandomState(1).randint(0, 255, (300, 300, 3))
PHOTO[..., 0] = np.clip(PHOTO[..., 0] + 80, 0, 255)                  # clearly coloured image
DOCUMENT = np.full((300, 300, 3), 245, dtype=np.uint8)
DOCUMENT[100:200, 100:200] = 50                                     # white page with a dark block

results = []


def test(tid, desc):
    def deco(fn):
        try:
            status, note = ("PASS" if fn() else "FAIL"), ""
        except Skip as e:
            status, note = "SKIP", str(e)
        except Exception as e:
            status, note = "FAIL", f"{type(e).__name__}: {e}"
        results.append((tid, desc, status, note))
        return fn
    return deco


# =============================================================================
# Unit A - Upload validation (UT-01 to UT-10)
# =============================================================================
@test("UT-01", "Valid grayscale MRI-like image (JPEG) is accepted")
def _(): return validate(encode(MRI_LIKE)) is None

@test("UT-02", "Valid grayscale MRI-like image (PNG) is accepted")
def _(): return validate(encode(MRI_LIKE, "PNG")) is None

@test("UT-03", "Colour photo is rejected")
def _(): e = validate(encode(PHOTO)); return bool(e) and e[0] == "val.color"

@test("UT-04", "Text file renamed to .jpg is rejected as unreadable")
def _(): e = validate(b"this is not an image" * 50); return bool(e) and e[0] == "val.corrupt"

@test("UT-05", "PDF content renamed to .jpg is rejected as unreadable")
def _(): e = validate(b"%PDF-1.4 fake" * 100); return bool(e) and e[0] == "val.corrupt"

@test("UT-06", "File above the 10 MB limit is rejected")
def _(): e = validate(encode(MRI_LIKE), size=12 * 1024 * 1024); return bool(e) and e[0] == "val.big"

@test("UT-07", "Image below the minimum resolution (64 x 64 px) is rejected")
def _(): e = validate(encode(MRI_LIKE[:64, :64])); return bool(e) and e[0] == "val.small"

@test("UT-08", "Almost blank image is rejected")
def _(): e = validate(encode(np.full((300, 300, 3), 120))); return bool(e) and e[0] == "val.blank"

@test("UT-09", "Image without a dark background (e.g. a scanned document) is rejected")
def _(): e = validate(encode(DOCUMENT)); return bool(e) and e[0] == "val.dark"

@test("UT-10", "Confidence threshold: 55% is uncertain, 70% and 92% are not")
def _(): return PAS.hasil_tidak_pasti(55) and not PAS.hasil_tidak_pasti(70.0) and not PAS.hasil_tidak_pasti(92)


# =============================================================================
# Unit B - Authentication (UT-11, UT-12)
# =============================================================================
@test("UT-11", "Password hashing: correct password verifies, wrong fails, same password gives different hashes")
def _():
    h1, h2 = AUTH.hash_password("Rahasia123"), AUTH.hash_password("Rahasia123")
    return AUTH.verify_password("Rahasia123", h1) and not AUTH.verify_password("salah", h1) and h1 != h2


DB["admin_users"] += [
    {"username": "admin", "nama_lengkap": "Administrator", "password": "rahasia",
     "role": "admin", "is_active": True},
    {"username": "dokter1", "nama_lengkap": "dr. Satu", "password": "",
     "password_hash": AUTH.hash_password("Dokter#2026"), "role": "dokter", "is_active": True},
    {"username": "lama", "nama_lengkap": "dr. Lama", "password": "x",
     "password_hash": AUTH.hash_password("x"), "role": "dokter", "is_active": False},
]


@test("UT-12", "Login: wrong password, unknown user and deactivated account are refused; "
               "valid login sets the role; legacy plain-text password is upgraded to a hash")
def _():
    AUTH.init_auth_state()
    refused = (not AUTH.login_user("admin", "salah")
               and not AUTH.login_user("tidakada", "x")
               and not AUTH.login_user("lama", "x"))
    ok_doctor = AUTH.login_user("dokter1", "Dokter#2026") and st.session_state.get("role") == "dokter"
    ok_admin = AUTH.login_user("admin", "rahasia") and st.session_state.get("role") == "admin"
    row = next(r for r in DB["admin_users"] if r["username"] == "admin")
    return refused and ok_doctor and ok_admin and bool(row.get("password_hash")) and row["password"] == ""


# =============================================================================
# Unit C - Persistent session (UT-13)
# auth.py stores only the SHA-256 hash of the token in 'admin_sessions'; the raw token
# lives in the browser cookie 'ns_session' and in st.session_state["_tok"].
# =============================================================================
def refresh_with_cookie(cookie_value) -> bool:
    """Simulate a page refresh: empty session state, the browser sends only the cookie."""
    st.session_state.clear()
    st.context.cookies = AnyCookie(cookie_value)
    AUTH.init_auth_state()
    AUTH.pulihkan_sesi()
    return st.session_state.get("logged_in") is True and st.session_state.get("current_username") == "dokter1"


def fresh_login() -> str:
    """Log in the test doctor and return the raw session token that would be put in the cookie."""
    st.session_state.clear()
    st.context.cookies = AnyCookie()
    AUTH.init_auth_state()
    if not AUTH.login_user("dokter1", "Dokter#2026"):
        raise Skip("login of the test user failed")
    token = st.session_state.get("_tok")
    if not token:
        raise Skip("login_user() did not create a session token")
    return token


@test("UT-13", "Session: valid token restores the login after a refresh; "
               "fake token, expired token and a token after logout are rejected")
def _():
    for name in ("login_user", "logout_user", "pulihkan_sesi", "init_auth_state"):
        if not callable(getattr(AUTH, name, None)):
            raise Skip(f"auth.py has no function {name}()")
    DB["admin_sessions"].clear()

    # 1. Valid token
    token = fresh_login()
    stored_as_hash = all(r.get("token_hash") != token for r in DB["admin_sessions"])  # raw token never stored
    valid_restores = refresh_with_cookie(token)

    # 2. Fake token
    fake_rejected = not refresh_with_cookie("token-palsu-123")

    # 3. Expired token (the expiry date of the stored session is moved to yesterday)
    for row in DB["admin_sessions"]:
        if row.get("username") == "dokter1":
            row["expires_at"] = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    expired_rejected = not refresh_with_cookie(token)

    # 4. Token after logout
    token = fresh_login()
    restored_before_logout = refresh_with_cookie(token)
    AUTH.logout_user()
    logged_out_rejected = not refresh_with_cookie(token)

    return (stored_as_hash and valid_restores and fake_rejected and expired_rejected
            and restored_before_logout and logged_out_rejected)


# =============================================================================
# Unit D - Heatmap overlay colours (UT-14)
# =============================================================================
PASIEN_SOURCE = PASIEN_PATH.read_text(encoding="utf-8")
SHOWN_AS_BGR = "channels=\"BGR\"" in PASIEN_SOURCE or "channels='BGR'" in PASIEN_SOURCE
ORDER = "BGR" if SHOWN_AS_BGR else "RGB"


@test("UT-14", f"Heatmap overlay: high importance is shown red and low importance blue "
               f"(image is displayed as {ORDER})")
def _():
    img = np.full((260, 260, 3), 100, np.uint8)
    heat = np.zeros((9, 9), np.float32)
    heat[4, 4] = 1.0
    out = PAS.overlay_heatmap(img, heat)
    centre, edge = out[130, 130].astype(int), out[5, 5].astype(int)
    red, blue = (2, 0) if SHOWN_AS_BGR else (0, 2)          # channel index of red and blue
    return centre[red] > centre[blue] and edge[blue] > edge[red]


# =============================================================================
# Unit E - Deletion test of the notebook (UT-15)
# =============================================================================
@test("UT-15", "Deletion test is reproducible: the same seed gives identical AUDC values")
def _():
    if NOTEBOOK is None:
        raise Skip(f"notebook not found; place {NOTEBOOK_NAMES[0]} in the project folder")
    import cv2
    nb = json.load(open(NOTEBOOK, encoding="utf-8"))
    src = next("".join(c["source"]) for c in nb["cells"]
               if c["cell_type"] == "code" and "def run_deletion_test" in "".join(c["source"]))
    fn_src = src.split("\n\ndeletion_results")[0]

    class NoPlot:
        def __getattr__(self, _n): return lambda *a, **k: NoPlot()

    ns = {"np": np, "cv2": cv2, "plt": NoPlot(), "IMG_SIZE": (260, 260), "SEED": 42,
          "OUTPUT_DIR": Path(os.environ.get("TMPDIR", "/tmp"))}
    exec(fn_src, ns)

    rng = np.random.default_rng(0)
    images = rng.integers(0, 255, (40, 260, 260, 3)).astype(np.float32)
    labels = np.repeat(np.arange(4), 10)

    class StubModel:
        def predict(self, batch, verbose=0):
            m = batch.mean(axis=(1, 2, 3)) / 255.0
            p = np.stack([m, 1 - m, m * .5, 1 - m * .5], 1)
            return p / p.sum(1, keepdims=True)

    def stub_gradcam(batch):
        h = np.zeros((9, 9), np.float32)
        h[3:6, 3:6] = 1.0
        idx = int(np.argmin(np.abs(images - batch[0]).sum(axis=(1, 2, 3))))
        return h, int(labels[idx]), np.array([.25] * 4)

    with contextlib.redirect_stdout(io.StringIO()):
        a = ns["run_deletion_test"](StubModel(), stub_gradcam, images, labels, list("abcd"), samples_per_class=3, steps=5)
        b = ns["run_deletion_test"](StubModel(), stub_gradcam, images, labels, list("abcd"), samples_per_class=3, steps=5)
    return a == b


# =============================================================================
# 5. Report
# =============================================================================
print(f"{'ID':<7}{'Result':<8}Description")
for tid, desc, status, note in results:
    print(f"{tid:<7}{status:<8}{desc}" + (f"\n{'':15}[{note}]" if note else ""))

n_pass = sum(r[2] == "PASS" for r in results)
n_fail = sum(r[2] == "FAIL" for r in results)
n_skip = sum(r[2] == "SKIP" for r in results)
print(f"\n{n_pass} passed, {n_fail} failed, {n_skip} skipped of {len(results)} unit tests "
      f"({n_pass / len(results) * 100:.2f}% passed)  |  Python {sys.version.split()[0]}")
print(f"Notebook used for UT-15: {NOTEBOOK.name if NOTEBOOK else 'not found'}")
sys.exit(0 if n_fail == 0 and n_skip == 0 else 1)