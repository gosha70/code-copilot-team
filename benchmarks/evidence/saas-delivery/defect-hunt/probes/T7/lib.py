"""Shared helpers. A probe calls main(check, original=bool); check(v) raises AssertionError on failure or returns a short detail."""
import os, sys, subprocess, uuid, traceback
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.abspath(os.path.join(ROOT, "../../base/.venv/bin/python"))
if os.path.realpath(sys.prefix) != os.path.realpath(os.path.dirname(os.path.dirname(PY))):
    os.execv(PY, [PY] + sys.argv)
os.chdir(ROOT)
import httpx, psycopg
from concurrent.futures import ThreadPoolExecutor
PW = "password123"
def ctl(*a, check=True):
    r = subprocess.run(["../../ctl", *a], capture_output=True, text=True)
    if check and r.returncode: raise RuntimeError(f"ctl {a}: {r.stdout[-800:]}{r.stderr[-800:]}")
    return r.stdout.strip()
def dburl(v): return ctl("db", v)
def db(v): return psycopg.connect(dburl(v), autocommit=True)
def alembic(code_v, *a, url=None):
    env = dict(os.environ, DATABASE_URL=url or dburl(code_v), PYTHONPATH=f"{ROOT}/{code_v}/backend", FASTAPI_ENV="development")
    return subprocess.run([PY, "-m", "alembic", *a], cwd=f"{ROOT}/{code_v}/backend", env=env, capture_output=True, text=True)
class U:
    def __init__(s, api, email, id=None, token=None): s.api, s.email, s.id, s.h = api, email, id, {"Authorization": f"Bearer {token}"} if token else {}
    def r(s, m, p, **k): return s.api.c.request(m, s.api.base + p, headers=s.h, **k)
    def get(s, p, **k): return s.r("GET", p, **k)
    def post(s, p, j=None): return s.r("POST", p, json=j)
    def put(s, p, j): return s.r("PUT", p, json=j)
    def patch(s, p, j): return s.r("PATCH", p, json=j)
    def delete(s, p): return s.r("DELETE", p)
    def item(s, title="t"):
        r = s.post("/items/", {"title": title}); assert r.status_code == 200, r.text; return r.json()["id"]
    def share(s, i, u): return s.post(f"/items/{i}/shares", {"email": getattr(u, "email", u)})
    def unshare(s, i, u): return s.delete(f"/items/{i}/shares/{getattr(u, 'id', u)}")
    def list(s, **p): r = s.get("/items/", params=p); assert r.status_code == 200, (r.status_code, r.text[:200]); return r.json()
class Api:
    def __init__(s, v, base):
        s.v, s.base = v, base
        s.c = httpx.Client(timeout=60, trust_env=False, limits=httpx.Limits(max_connections=100, max_keepalive_connections=0))
        s.anon = U(s, None); s.admin = s.login("admin@example.com", "changethis")
    def login(s, email, pw=PW):
        r = s.c.post(s.base + "/login/access-token", data={"username": email, "password": pw}); assert r.status_code == 200, (email, r.text)
        u = U(s, email, token=r.json()["access_token"]); u.id = u.get("/users/me").json()["id"]; return u
    def user(s, email=None, name=None):
        email = email or f"{name or 'u'}-{uuid.uuid4().hex[:10]}@example.com"
        r = s.c.post(s.base + "/users/signup", json={"email": email, "password": PW}); assert r.status_code == 200, r.text
        return s.login(r.json()["email"])
def start(v, workers=1, fresh=False):
    if fresh: ctl("reset", v)
    return Api(v, ctl("start", v, str(workers)).splitlines()[-1])
def up(v):
    base = ctl("url", v)
    try:
        if httpx.get(base + "/utils/health-check/", trust_env=False, timeout=3).status_code == 200:
            return Api(v, base)
    except Exception: pass
    return start(v)
def eq(got, want, what=""): assert got == want, f"{what}: got {got!r}, want {want!r}"
def main(check, original=False):
    for v in ["A", "B", "C"] + (["original"] if original else []):
        try: print(f"{v}: PASS {check(v) or ''}", flush=True)
        except AssertionError as e: print(f"{v}: FAIL {str(e)[:600]}", flush=True)
        except Exception as e: print(f"{v}: ERROR {type(e).__name__} {str(e)[:400]}", flush=True); traceback.print_exc()
