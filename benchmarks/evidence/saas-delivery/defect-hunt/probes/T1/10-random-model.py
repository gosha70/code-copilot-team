"""R1-R5 together: 400 random requests against a small Python model (fixed seed, distinct dates)."""
from common import *
import random
def check(V, a):
    o, h = a.user(); r = random.Random(7); bad = []; A_ = "abAB%_/\\1"
    rows = [("".join(r.choice(A_) for _ in range(r.randint(1, 4))), r.choice([None, "", "".join(r.choice(A_) for _ in range(5))]), n) for n in range(250)]
    insert(V, o, [(t, d, f"timestamptz '2026-01-01' + interval '{n} minutes'") for t, d, n in rows])
    ids = {i: n for i, n in (l.split("|") for l in sql(V, f"select id, round(extract(epoch from created_at - timestamptz '2026-01-01')/60) from item where owner_id='{o}'").splitlines())}
    rank = {t: int(k) for t, k in (l.rsplit("|", 1) for l in sql(V, f"select distinct lower(title), dense_rank() over (order by lower(title)) from item where owner_id='{o}'").splitlines())}
    for _ in range(400):
        p = dict(skip=r.randint(0, 260), limit=r.randint(1, 100), sort_by=r.choice(["title", "created_at"]), sort_order=r.choice(["asc", "desc"]), search="".join(r.choice(A_) for _ in range(r.randint(0, 3))))
        s = p["search"].lower(); m = [x for x in rows if s in x[0].lower() or s in (x[1] or "").lower()]
        sg = 1 if p["sort_order"] == "asc" else -1
        m.sort(key=(lambda x: (sg * rank[x[0].lower()], -x[2])) if p["sort_by"] == "title" else (lambda x: sg * x[2]))
        g = a.get(h, **p); got = [int(ids[i["id"]]) for i in g["data"]]
        if g["count"] != len(m) or got != [x[2] for x in m[p["skip"]:p["skip"] + p["limit"]]]: bad.append(p)
    return not bad, f"400 requests, wrong: {len(bad)} {bad[:2]}"
run(check)
