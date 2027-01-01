"""R3/R5: walking all pages gives every item once, also when created_at and title are all equal (bulk import), with updates in between."""
from common import *
def check(V, a):
    o, h = a.user(); bad = []
    insert(V, o, [(["Same", "same", "SAME", "other"][i % 4], f"needle {i}" if i % 3 else "hay", "timestamptz '2026-01-01'") for i in range(700)])
    for by in ("created_at", "title"):
        for od in ("asc", "desc"):
            for s, n in ((None, 700), ("NEEDLE", 466)):
                for lim in (7, 100):
                    ids, counts, k = [], set(), 0
                    while True:
                        p = dict(sort_by=by, sort_order=od, skip=k, limit=lim) | ({"search": s} if s else {})
                        g = a.get(h, **p); counts.add(g["count"])
                        if not g["data"]: break
                        ids += [i["id"] for i in g["data"]]; k += lim
                        if k == 5 * lim: sql(V, f"update item set description=description where owner_id='{o}' and random()<.3")
                    if len(ids) != n or len(set(ids)) != n or counts != {n}: bad.append((by, od, s, lim, len(ids), len(set(ids)), counts))
    return not bad, f"16 walks, wrong (sort, order, search, limit, rows, distinct, counts): {bad}"
run(check)
