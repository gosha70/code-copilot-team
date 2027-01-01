"""R2: title order without case, equal titles newest first in both directions; defaults."""
from common import *
def check(V, a):
    o, h = a.user(); bad = []
    rows = [("banana", 1), ("Apple", 2), ("APPLE", 3), ("cherry", 4), ("apple", 5), ("Banana", 6), ("Zoo", 7), ("aardvark", 8), ("ÉCOLE", 9), ("école", 10)]
    insert(V, o, [(t, str(n), f"timestamptz '2026-01-01' + interval '{n} hours'") for t, n in rows])
    g = lambda **p: [int(i["description"]) for i in a.get(h, **p)["data"]]
    asc = g(sort_by="title", sort_order="asc"); desc = g(sort_by="title", sort_order="desc")
    key = dict((n, t.lower()) for t, n in rows)
    for name, got in (("asc", asc), ("desc", desc)):
        groups = []
        for n in got:
            if not groups or key[groups[-1][-1]] != key[n]: groups.append([n])
            else: groups[-1].append(n)
        if len(groups) != 6 or any(x != sorted(x, reverse=True) for x in groups): bad.append((name, groups))
    if [n for n in asc if n < 9] != [8,5,3,2,6,1,4,7]: bad.append(("asc order", asc))
    if [n for n in desc if n < 9] != [7,4,6,1,5,3,2,8]: bad.append(("desc order", desc))
    if g(sort_by="title") != desc: bad.append("title alone is not desc")
    if g() != list(range(10, 0, -1)) or g(sort_by="created_at") != g() or g(sort_order="desc") != g(): bad.append("default")
    if g(sort_order="asc") != list(range(1, 11)): bad.append("created asc")
    return not bad, f"wrong: {bad}"
run(check)
