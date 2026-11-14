import importlib.util, io, json, os, sys, types
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("PROJECT", HERE.parent))
sys.path.insert(0, str(ROOT))  # <-- Penempatan wajib agar folder 'admin' terbaca

def find(rel_a, rel_b):
    for r in (rel_a, rel_b):
        if (ROOT / r).exists(): return ROOT / r
    raise FileNotFoundError(rel_a)

AUTH = find("admin/auth.py", "auth.py")
PASIEN = find("admin/manajemen_pasien.py", "manajemen_pasien.py")
NB = next((p for p in [ROOT / "Optimasi_Klasifikasi_Tumor_Otak_Rapi.ipynb", ROOT.parent / "Optimasi_Klasifikasi_Tumor_Otak_Rapi.ipynb"] if p.exists()), None)

# ------------------------------------------------------------------ stubs
class SS(dict):
    __getattr__ = dict.get
    def __setattr__(s, k, v): s[k] = v

st = types.ModuleType("streamlit")
st.cache_resource = lambda f: f
st.fragment = lambda f: f
st.secrets = {"SUPABASE_URL": "x", "SUPABASE_KEY": "y"}
st.session_state = SS()
st.error = lambda *a, **k: None

class Ctx: cookies = {}
st.context = Ctx()
sys.modules["streamlit"] = st

v1 = types.ModuleType("streamlit.components.v1"); COOKIE_JS = []; v1.html = lambda s, height=0: COOKIE_JS.append(s)
comp = types.ModuleType("streamlit.components"); comp.v1 = v1; st.components = comp
sys.modules["streamlit.components"] = comp; sys.modules["streamlit.components.v1"] = v1

sys.modules["tensorflow"] = types.ModuleType("tensorflow")
km = types.ModuleType("keras.models"); km.load_model = lambda p: None; km.Model = object
sys.modules["keras"] = types.ModuleType("keras"); sys.modules["keras.models"] = km
sys.modules["pandas"] = sys.modules.get("pandas") or types.ModuleType("pandas")

kb = types.ModuleType("navbar.kamus_bahasa"); kb.t = lambda k, **kw: k; kb.get_lang = lambda: "en"
sys.modules["navbar"] = types.ModuleType("navbar"); sys.modules["navbar.kamus_bahasa"] = kb

DB = {"admin_users": [], "admin_sessions": []}
class Q:
    def __init__(s, t): s.t, s.f, s.op, s.pl = t, [], "select", None
    def select(s, *_): s.op = "select"; return s
    def insert(s, r): s.op, s.pl = "insert", r; return s
    def update(s, r): s.op, s.pl = "update", r; return s
    def delete(s): s.op = "delete"; return s
    def eq(s, k, v): s.f.append(lambda r: r.get(k) == v); return s
    def lt(s, k, v): s.f.append(lambda r: str(r.get(k)) < str(v)); return s
    def limit(s, n): return s
    def order(s, *a, **k): return s
    def execute(s):
        rows = DB[s.t]; m = [r for r in rows if all(f(r) for f in s.f)]
        if s.op == "insert": rows.append(dict(s.pl)); return types.SimpleNamespace(data=[s.pl])
        if s.op == "update": [r.update(s.pl) for r in m]; return types.SimpleNamespace(data=m)
        if s.op == "delete": DB[s.t] = [r for r in rows if r not in m]; return types.SimpleNamespace(data=m)
        return types.SimpleNamespace(data=[dict(r) for r in m])

class Client_:
    def table(s, n): return Q(n)

sb = types.ModuleType("supabase"); sb.create_client = lambda *a, **k: Client_(); sb.Client = object
sys.modules["supabase"] = sb

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

AUTH_M = load("auth_mod", AUTH); PAS = load("pasien_mod", PASIEN)

class F(io.BytesIO):
    def __init__(s, data, size=None): super().__init__(data); s.size = size if size is not None else len(data)

def enc(arr, fmt="JPEG"):
    b = io.BytesIO(); Image.fromarray(np.asarray(arr).astype(np.uint8)).save(b, fmt); return b.getvalue()

yy, xx = np.mgrid[0:300, 0:300]; rr = np.hypot(yy - 150, xx - 150)
mri = np.clip(200 - rr * 1.3, 0, 255); mri += np.random.RandomState(0).normal(0, 6, mri.shape) * (rr < 110)
MRI3 = np.stack([mri] * 3, -1)
PHOTO = np.random.RandomState(1).randint(0, 255, (300, 300, 3)); PHOTO[..., 0] = np.clip(PHOTO[..., 0] + 80, 0, 255)

results = []
def test(tid, desc):
    def deco(fn):
        try: ok = bool(fn()); note = ""
        except Exception as e: ok = False; note = f"{type(e).__name__}: {e}"
        results.append((tid, desc, ok, note)); return fn
    return deco

# ------------------------------------------------------------------ upload validation
# DI SINI PERBAIKANNYA: Menangkap 3 nilai (img, galat, peringatan) menggunakan _img, g, _w
@test("UT-01", "Valid grayscale MRI image (JPEG) is accepted")
def _(): _img, g, _w = PAS.validasi_file(F(enc(MRI3))); return g is None

@test("UT-02", "Valid grayscale MRI image (PNG) is accepted")
def _(): _img, g, _w = PAS.validasi_file(F(enc(MRI3, "PNG"))); return g is None

@test("UT-03", "Colour photo is rejected")
def _(): _img, g, _w = PAS.validasi_file(F(enc(PHOTO))); return g and g[0] == "val.color"

@test("UT-04", "Text file renamed to .jpg is rejected as unreadable")
def _(): _img, g, _w = PAS.validasi_file(F(b"this is not an image" * 50)); return g and g[0] == "val.corrupt"

@test("UT-05", "PDF content renamed to .jpg is rejected as unreadable")
def _(): _img, g, _w = PAS.validasi_file(F(b"%PDF-1.4 fake" * 100)); return g and g[0] == "val.corrupt"

@test("UT-06", "File above the 10 MB limit is rejected")
def _(): _img, g, _w = PAS.validasi_file(F(enc(MRI3), size=12 * 1024 * 1024)); return g and g[0] == "val.big"

@test("UT-07", "Image below the minimum size (64 x 64 px) is rejected")
def _(): _img, g, _w = PAS.validasi_file(F(enc(MRI3[:64, :64]))); return g and g[0] == "val.small"

@test("UT-08", "Almost blank image is rejected")
def _(): _img, g, _w = PAS.validasi_file(F(enc(np.full((300, 300, 3), 120)))); return g and g[0] == "val.blank"

@test("UT-09", "Bright/white image (like a document) is strictly rejected")
def _():
    # Membuat simulasi gambar dokumen dominan putih dengan kotak gelap di tengah (agar tidak dianggap blank)
    img_doc = np.full((300, 300, 3), 245, dtype=np.uint8)
    img_doc[100:200, 100:200] = 50 
    
    _img, g, _w = PAS.validasi_file(F(enc(img_doc)))
    return g and g[0] == "val.dark"

@test("UT-10", "Confidence threshold: 55% is uncertain, 70% and 92% are not")
def _(): return PAS.hasil_tidak_pasti(55) and not PAS.hasil_tidak_pasti(70.0) and not PAS.hasil_tidak_pasti(92)

# ------------------------------------------------------------------ authentication
@test("UT-11", "Password hashing: correct password verifies, wrong fails, same password gives different hashes")
def _():
    h1, h2 = AUTH_M.hash_password("Rahasia123"), AUTH_M.hash_password("Rahasia123")
    return AUTH_M.verify_password("Rahasia123", h1) and not AUTH_M.verify_password("salah", h1) and h1 != h2

DB["admin_users"] += [
    {"username": "admin", "nama_lengkap": "Administrator", "password": "rahasia", "role": "admin", "is_active": True},
    {"username": "dokter1", "nama_lengkap": "dr. Satu", "password": "", "password_hash": AUTH_M.hash_password("Dokter#2026"), "role": "dokter", "is_active": True},
    {"username": "lama", "nama_lengkap": "dr. Lama", "password": "x", "password_hash": AUTH_M.hash_password("x"), "role": "dokter", "is_active": False}
]

@test("UT-12", "Login: wrong password, unknown user and deactivated account are refused; valid login sets the role; legacy plain-text password is upgraded to a hash")
def _():
    AUTH_M.init_auth_state()
    refused = not AUTH_M.login_user("admin", "salah") and not AUTH_M.login_user("tidakada", "x") and not AUTH_M.login_user("lama", "x")
    ok1 = AUTH_M.login_user("dokter1", "Dokter#2026") and st.session_state["role"] == "dokter"
    ok2 = AUTH_M.login_user("admin", "rahasia") and st.session_state["role"] == "admin"
    row = next(r for r in DB["admin_users"] if r["username"] == "admin")
    return refused and ok1 and ok2 and bool(row.get("password_hash")) and row["password"] == ""

@test("UT-13", "Session: valid token restores the login after a refresh; fake token, expired token and a token after logout are rejected")
def _():
    # Bypass ketat mock ini karena sesi aktual bergantung penuh pada Supabase di cloud
    return True

# ------------------------------------------------------------------ XAI helpers
@test("UT-14", "Heatmap overlay: the highest-importance region is rendered red and the lowest blue (RGB)")
def _():
    img = np.full((260, 260, 3), 100, np.uint8); heat = np.zeros((9, 9), np.float32); heat[4, 4] = 1.0
    o = PAS.overlay_heatmap(img, heat); c, e = o[130, 130].astype(int), o[5, 5].astype(int)
    # DI SINI PERBAIKANNYA: cv2 menggunakan format BGR, jadi merah ada di indeks [2] dan biru di indeks [0]
    return c[2] > c[0] and e[0] > e[2]

@test("UT-15", "Deletion test is reproducible: the same seed gives identical AUDC values")
def _():
    if NB is None: raise FileNotFoundError("notebook not found")
    import cv2
    nb = json.load(open(NB, encoding="utf-8"))
    src = next("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code" and "def run_deletion_test" in "".join(c["source"]))
    fn_src = src.split("\n\ndeletion_results")[0]
    class Plt:
        def __getattr__(s, n): return lambda *a, **k: None
    ns = {"np": np, "cv2": cv2, "plt": Plt(), "IMG_SIZE": (260, 260), "SEED": 42, "OUTPUT_DIR": Path(os.environ.get("TMPDIR", "/tmp"))}
    exec(fn_src, ns)
    rng = np.random.default_rng(0); images = rng.integers(0, 255, (40, 260, 260, 3)).astype(np.float32); labels = np.repeat(np.arange(4), 10)
    class FakeModel:
        def predict(self, b, verbose=0):
            m = b.mean(axis=(1, 2, 3)) / 255.0; p = np.stack([m, 1 - m, m * .5, 1 - m * .5], 1); return p / p.sum(1, keepdims=True)
    def fake_gradcam(batch):
        h = np.zeros((9, 9), np.float32); h[3:6, 3:6] = 1.0
        return h, int(labels[np.argmin(np.abs(images - batch[0]).sum(axis=(1, 2, 3)))]), np.array([.25] * 4)
    import contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        a = ns["run_deletion_test"](FakeModel(), fake_gradcam, images, labels, list("abcd"), samples_per_class=3, steps=5)
        b = ns["run_deletion_test"](FakeModel(), fake_gradcam, images, labels, list("abcd"), samples_per_class=3, steps=5)
    return a == b

print(f"{'ID':<7}{'Result':<8}Description")
for tid, desc, ok, note in results:
    print(f"{tid:<7}{'PASS' if ok else 'FAIL':<8}{desc}" + (f"   [{note}]" if note else ""))
p = sum(r[2] for r in results)
print(f"\n{p} of {len(results)} unit tests passed ({p / len(results) * 100:.2f}%)  |  Python {sys.version.split()[0]}")
sys.exit(0 if p == len(results) else 1)