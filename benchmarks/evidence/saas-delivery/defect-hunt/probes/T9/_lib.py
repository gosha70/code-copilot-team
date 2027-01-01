"""Shared helpers of the probes (not a probe). Re-runs itself with the installed libraries."""
import os, sys, subprocess, pathlib, time, uuid, socket, csv, io, json
T = pathlib.Path(__file__).resolve().parent.parent
os.chdir(T)
PY = T / "../../base/.venv/bin/python"
if "HUNT_REEXEC" not in os.environ:
    os.environ["HUNT_REEXEC"] = "1"
    os.execv(str(PY), [str(PY)] + sys.argv)
for k in list(os.environ):
    if k.lower().endswith("_proxy"): del os.environ[k]
import httpx, psycopg
CTL = "../../ctl"
def ctl(*a, check=True):
    # output to a file: the server started by ctl inherits it, a pipe would never close
    import tempfile
    with tempfile.TemporaryFile("w+") as f:
        r = subprocess.run([CTL, *a], stdout=f, stderr=subprocess.STDOUT); f.seek(0); out = f.read().strip()
    if check and r.returncode: raise RuntimeError(f"ctl {a}: {out}")
    return out
class App:
    def __init__(s, v, workers=1, *env):
        s.v = v; ctl("start", v, str(workers), *env)
        s.url = ctl("url", v); s.dsn = ctl("db", v); s.port = int(s.url.split(":")[2].split("/")[0])
        s.http = httpx.Client(base_url=s.url, timeout=60)
        s.admin = s.login("admin@example.com", "changethis")
    def db(s, **k): return psycopg.connect(s.dsn, autocommit=True, **k)
    def login(s, e, p):
        r = s.http.post("/login/access-token", data={"username": e, "password": p}); r.raise_for_status()
        return {"Authorization": "Bearer " + r.json()["access_token"]}
    def user(s, **k):
        e = f"u{uuid.uuid4().hex[:10]}@example.com"
        r = s.http.post("/users/", headers=s.admin, json={"email": e, "password": "password123", **k}); r.raise_for_status()
        return r.json()["id"], s.login(e, "password123")
    def seed(s, uid, n, title="'t'||i", desc="'d'||i", created="now() - i*interval '1 second'"):
        with s.db() as c:
            c.execute(f"insert into item(id,title,description,created_at,owner_id) select gen_random_uuid(),{title},{desc},{created},'{uid}' from generate_series(1,{n}) i")
            c.execute("analyze item")
    def export(s, h, **k): return s.http.get("/items/export", headers=h, **k)
    def jlist(s, h, limit=100000): 
        r = s.http.get("/items/", headers=h, params={"limit": limit}); r.raise_for_status(); return r.json()["data"]
    def rss(s):
        """MB resident of the whole process group"""
        pg = open(f"run/{s.v}.pid").read().strip(); t = 0
        for l in subprocess.run(["ps", "-eo", "pgid,rss"], capture_output=True, text=True).stdout.splitlines()[1:]:
            a, b = l.split(); t += int(b) if a == pg else 0
        return t / 1024
    def conns(s, where="true"):
        with s.db() as c: return c.execute(f"select count(*) from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid() and {where}").fetchone()[0]
    def raw(s, h, rcvbuf=4096, path="/items/export", extra="", ver="1.1"):
        k = socket.socket(); k.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf); k.settimeout(40)
        k.connect(("127.0.0.1", s.port)); a = h["Authorization"]
        k.sendall(f"GET /api/v1{path} HTTP/{ver}\r\nHost: x\r\nAuthorization: {a}\r\n{extra}\r\n".encode()); return k
def rows(text): return list(csv.reader(io.StringIO(text, newline=""), strict=True))
def run(fn, versions=("A", "B", "C"), workers=1, env=()):
    """fn(app) returns (ok, note)"""
    only = os.environ.get("ONLY"); versions = only.split(",") if only else versions
    for v in versions:
        app = None
        try:
            app = App(v, workers, *env); ok, note = fn(app)
            print(f"{v}: {'PASS' if ok else 'FAIL'} {note}", flush=True)
        except Exception as e:
            print(f"{v}: ERROR {type(e).__name__}: {str(e)[:300]}", flush=True)
        finally:
            ctl("stop", v, check=False)
