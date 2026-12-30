"""Restart with 3 worker processes and another time zone: same answers before and after, over many connections."""
from common import *
def check(V, a):
    o, h = a.user(); insert(V, o, [(["b", "A", "a"][i % 3], str(i), "timestamptz '2026-03-01'") for i in range(60)])
    qs = [dict(sort_by=b, sort_order=d, limit=20, skip=20) for b in ("title", "created_at") for d in ("asc", "desc")]
    ref = [a.get(h, **q) for q in qs]
    r = ctl("start", V, "3", "PGTZ=Asia/Kolkata", "TZ=Asia/Kolkata")
    try:
        if r.returncode: return False, "no start " + r.stderr[:200]
        ids = lambda g: ([i["id"] for i in g["data"]], g["count"])
        bad = sum(ids(httpx.get(a.url + "/items/", headers=h, params=q, trust_env=False).json()) != ids(x) for _ in range(10) for q, x in zip(qs, ref))
    finally: ctl("start", V)
    return bad == 0, f"{bad} of 40 answers differ"
run(check)
