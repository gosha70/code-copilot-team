# R4: every item exactly once at sizes around internal pages, with equal created_at and NULL created_at for thousands of rows
from _lib import *
def f(a):
    bad = []
    for n, nul in [(1,0),(999,0),(1000,0),(1001,0),(2000,0),(3000,1),(0,1000),(0,1001),(1000,1000),(2500,2500)]:
        for created in ("'2026-01-01T00:00:00.123456Z'::timestamptz", "now() - (i/7)*interval '1 microsecond'"):
            uid, h = a.user()
            if n: a.seed(uid, n, created=created)
            if nul: a.seed(uid, nul, created="null")
            r = a.export(h); R = rows(r.text)[1:]
            with a.db() as c: W = [str(x[0]) for x in c.execute("select id from item where owner_id=%s", (uid,))]
            ids = [x[0] for x in R]; ds = [x[3] for x in R if x[3]]
            if sorted(ids) != sorted(W): bad.append((n, nul, len(ids), len(set(ids))))
            if ds != sorted(ds, reverse=True) : bad.append((n, nul, "order"))
    return not bad, bad or "20 combinations complete, no duplicates"
run(f)
