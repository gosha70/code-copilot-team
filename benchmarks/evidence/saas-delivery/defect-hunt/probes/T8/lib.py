"""Shared helpers of the probes (T8, login lock)."""
import os, sys, subprocess, time, uuid, re
from pathlib import Path
T = Path(__file__).resolve().parents[1]
PY = T.parents[1] / "base/.venv/bin/python"
if "base/.venv" not in sys.prefix:
    os.execv(str(PY), [str(PY), *sys.argv])
import httpx, psycopg
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
CTL = str(T.parents[1] / "ctl")
VS = ["A", "B", "C"]

def ctl(*a, ok=True):
    r = subprocess.run([CTL, *map(str, a)], cwd=T, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if ok and r.returncode: raise RuntimeError(f"ctl {a}: {r.stdout[-1500:]} {r.stderr[-500:]}")
    return r.stdout.strip()

class V:
    def __init__(s, name, workers=1, fresh=False, **env):
        s.name = name
        if fresh: ctl("reset", name)
        s.start(workers, **env)
    def start(s, workers=1, **env):
        s.url = ctl("start", s.name, workers, *[f"{k}={v}" for k, v in env.items()]).splitlines()[-1]
        s.dsn = ctl("db", s.name); s.c = httpx.Client(base_url=s.url, timeout=60, limits=httpx.Limits(max_connections=200, max_keepalive_connections=0))
    def stop(s): ctl("stop", s.name, ok=False)
    def db(s, q, args=None):
        with psycopg.connect(s.dsn, autocommit=True) as c:
            cur = c.execute(q, args); return cur.fetchall() if cur.description else None
    def user(s, pw="rightpass1", email=None):
        email = email or f"u{uuid.uuid4().hex[:10]}@example.com"
        r = s.c.post("/users/signup", json={"email": email, "password": pw}); assert r.status_code == 200, r.text
        s.last_id = r.json()["id"]; return email
    def login(s, email, pw="wrongpass", url=None, client=None):
        return (client or s.c).post((url or "") + "/login/access-token", data={"username": email, "password": pw})
    def code(s, *a, **k): return s.login(*a, **k).status_code
    def token(s, email, pw="rightpass1"):
        r = s.login(email, pw); assert r.status_code == 200, r.text; return {"Authorization": "Bearer " + r.json()["access_token"]}
    def admin(s): return s.token("admin@example.com", "changethis")
    # --- fake database clock: a public.clock_timestamp() before pg_catalog's. All versions use clock_timestamp().
    def fake_clock(s, tz=None):
        s.db("create table if not exists public.fakeclock(off interval not null)"); s.db("delete from public.fakeclock"); s.db("insert into public.fakeclock values ('0')")
        s.db("create or replace function public.clock_timestamp() returns timestamptz language sql volatile as 'select pg_catalog.clock_timestamp() + off from public.fakeclock'")
        n = s.dsn.rsplit("/", 1)[1]
        s.db(f"alter database {n} set search_path = public, pg_catalog")
        if tz: s.db(f"alter database {n} set timezone = '{tz}'")
    def shift(s, seconds): s.db("update public.fakeclock set off = make_interval(secs => %s)", (seconds,))
    def set_now(s, iso): s.db("update public.fakeclock set off = make_interval(secs => extract(epoch from %s::timestamptz - pg_catalog.clock_timestamp())::float8)", (iso,))

def burst(fns):
    with ThreadPoolExecutor(len(fns)) as ex: return [f.result() for f in [ex.submit(f) for f in fns]]

def run(probe, versions=VS):
    """probe(name) -> list of problems (empty = pass), or (problems, info)"""
    vs = sys.argv[1:] or versions
    for v in vs:
        try:
            r = probe(v); p, info = r if isinstance(r, tuple) else (r, "")
            print(f"{v}: {'FAIL' if p else 'PASS'} {'; '.join(map(str, p))} {info}".rstrip(), flush=True)
        except Exception as e:
            if os.environ.get("TB"): import traceback; traceback.print_exc()
            print(f"{v}: ERROR {type(e).__name__}: {str(e)[:600]}", flush=True)
        finally: ctl("stop", v, ok=False)
