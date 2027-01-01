"""Shared helpers. Every probe defines check(V, api) -> (ok, text) and calls run(check)."""
import os, subprocess, sys, uuid, httpx
CTL = "../../ctl"
def ctl(*a, inp=None):
    return subprocess.run([CTL, *a], capture_output=True, text=True, input=inp)
def ensure(V):
    u = ctl("url", V).stdout.strip()
    try:
        if httpx.get(u + "/utils/health-check/", timeout=5, trust_env=False).status_code == 200: return u
    except Exception: pass
    r = ctl("start", V)
    if r.returncode: raise SystemExit(f"{V} did not start: {r.stdout}{r.stderr}")
    return u
def sql(V, q):
    r = ctl("psql", V, "-tA", "-v", "ON_ERROR_STOP=1", inp=q)
    if r.returncode: raise RuntimeError(r.stderr)
    return r.stdout.strip()
class Api:
    def __init__(s, V):
        s.V, s.url = V, ensure(V)
        s.c = httpx.Client(timeout=60, trust_env=False)
        s.admin = s.login("admin@example.com", "changethis")
    def login(s, e, p):
        r = s.c.post(s.url + "/login/access-token", data={"username": e, "password": p}); r.raise_for_status()
        return {"Authorization": "Bearer " + r.json()["access_token"]}
    def user(s):
        e = f"u{uuid.uuid4().hex}@example.com"
        r = s.c.post(s.url + "/private/users/", json={"email": e, "password": "password123", "full_name": "x"}); r.raise_for_status()
        return r.json()["id"], s.login(e, "password123")
    def add(s, h, title, desc=None):
        r = s.c.post(s.url + "/items/", headers=h, json={"title": title, "description": desc}); r.raise_for_status()
        return r.json()
    def raw(s, h, **p): return s.c.get(s.url + "/items/", headers=h, params=p)
    def get(s, h, **p):
        r = s.raw(h, **p)
        if r.status_code != 200: raise RuntimeError(f"HTTP {r.status_code} for {p}: {r.text[:150]}")
        return r.json()
    def titles(s, h, **p): return [i["title"] for i in s.get(h, **p)["data"]]
def insert(V, owner, rows):
    """rows: (title, description|None, created_at sql expression)"""
    q = lambda x: "null" if x is None else "'" + x.replace("'", "''") + "'"
    for i in range(0, len(rows), 2000):
        sql(V, "insert into item(id,title,description,created_at,owner_id) values " + ",".join(
            f"(gen_random_uuid(),{q(t)},{q(d)},{c},'{owner}')" for t, d, c in rows[i:i+2000]) + ";")
def run(check, versions=("A", "B", "C")):
    for V in versions:
        try: ok, txt = check(V, Api(V))
        except Exception as e: ok, txt = False, f"exception {type(e).__name__}: {str(e)[:300]}"
        print(f"{V}: {'PASS' if ok else 'FAIL'} {txt}", flush=True)
