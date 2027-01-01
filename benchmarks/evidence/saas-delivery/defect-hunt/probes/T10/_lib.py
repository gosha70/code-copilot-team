"""Shared helpers. Re-executes itself with the venv that holds httpx and psycopg."""
import os, sys, subprocess, time, uuid, threading, socket, random, warnings
from concurrent.futures import ThreadPoolExecutor
T = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.realpath(os.path.join(T, "../../base/.venv")) + "/bin/python"
if not os.environ.get("HUNT_VENV"):
    os.environ["HUNT_VENV"] = "1"
    os.execv(PY, [PY] + sys.argv)
os.chdir(T)
import httpx, psycopg

ALL = ["A", "B", "C"]
CTL = os.path.realpath(os.path.join(T, "../../ctl"))

def ctl(*a, check=True):
    # output to a file: the server inherits stdout, so a pipe would never close
    p = subprocess.run([CTL, *a], capture_output=True, text=True) if a[0] != "start" else None
    if p is None:
        out = f"run/ctl-{a[1]}.out"
        with open(out, "w") as f:
            r = subprocess.run([CTL, *a], stdout=f, stderr=f, stdin=subprocess.DEVNULL)
        if check and r.returncode:
            raise RuntimeError(open(out).read()[-1500:])
        return open(out).read()
    if check and p.returncode:
        raise RuntimeError(p.stdout[-800:] + p.stderr[-800:])
    return p.stdout.strip()

class V:
    def __init__(self, name, workers=1, start=True, fresh=True, **env):
        self.v = name
        self.url = ctl("url", name)
        self.dburl = ctl("db", name)
        if start:
            if fresh:
                ctl("reset", name)
            ctl("start", name, str(workers), *[f"{k}={x}" for k, x in env.items()])
            self.c = httpx.Client(base_url=self.url, timeout=90, limits=httpx.Limits(max_keepalive_connections=0))  # uvicorn closes a connection after a 500
            self.h = self.login("admin@example.com", "changethis")
    def db(self):
        return psycopg.connect(self.dburl, autocommit=True)
    def sql(self, q, *a):
        with self.db() as c:
            cur = c.execute(q, a or None)
            return cur.fetchall() if cur.description else None
    def login(self, e, p):
        r = httpx.post(self.url + "/login/access-token", data={"username": e, "password": p}, timeout=60)
        r.raise_for_status()
        return {"Authorization": "Bearer " + r.json()["access_token"]}
    def req(self, m, path, h=None, **k):
        return self.c.request(m, path, headers=self.h if h is None else h, **k)
    def mk(self, email=None, pw="password123", h=None, **k):
        r = self.req("POST", "/users/", h=h, json={"email": email or newmail(), "password": pw, **k})
        assert r.status_code == 200, (r.status_code, r.text)
        return r.json()
    def recs(self, uid=None):
        out, skip = [], 0
        while True:
            r = self.req("GET", f"/admin-actions/?skip={skip}&limit=100")
            assert r.status_code == 200, (r.status_code, r.text[:200])
            d = r.json()["data"]; out += d; skip += 100
            if len(d) < 100: break
        return [x for x in out if uid is None or x["user_id"] == uid]
    def me(self):
        return self.req("GET", "/users/me").json()

def newmail():
    return f"u{uuid.uuid4().hex[:12]}@example.com"

def par(fns):
    """run the functions at the same moment"""
    b = threading.Barrier(len(fns))
    def go(f):
        b.wait(); return f()
    with ThreadPoolExecutor(len(fns)) as ex:
        return [x.result() for x in [ex.submit(go, f) for f in fns]]

class Checks:
    def __init__(self): self.bad, self.notes, self.n = [], [], 0
    def __call__(self, ok, msg):
        self.n += 1
        if not ok: self.bad.append(str(msg))
        return ok
    def note(self, m): self.notes.append(str(m))

def run(fn, versions=ALL, together=False):
    """fn(name, checks): one line per version. together: all versions at once, for probes that mostly wait"""
    def one(name):
        c = Checks()
        try:
            fn(name, c)
        except Exception as e:
            c.bad.append(f"probe error {type(e).__name__}: {str(e)[:300]}")
        s = "; ".join(c.bad[:6]) if c.bad else f"{c.n} checks"
        if c.notes: s += " | " + "; ".join(c.notes)
        return f"{name}: {'FAIL' if c.bad else 'PASS'} {s}"
    if together:
        with ThreadPoolExecutor(len(versions)) as ex:
            for l in ex.map(one, versions): print(l, flush=True)
    else:
        for name in versions: print(one(name), flush=True)
