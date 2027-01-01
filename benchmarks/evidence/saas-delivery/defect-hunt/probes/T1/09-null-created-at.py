"""Items from before the created_at migration have no date. Default order as original; equal titles 'newest first'."""
from common import *
def check(V, a):
    o, h = a.user()
    insert(V, o, [("same", "undated", "null"), ("same", "old", "timestamptz '2025-01-01'"), ("same", "new", "timestamptz '2026-01-01'")])
    g = lambda **p: [i["description"] for i in a.get(h, **p)["data"]]
    d = g()
    if V == "original": return d == ["undated", "new", "old"], f"default {d}"
    t1, t2, ca = g(sort_by="title", sort_order="asc"), g(sort_by="title"), g(sort_order="asc")
    return d == ["undated", "new", "old"] and t1 == t2 == d and ca == ["old", "new", "undated"], f"default {d}; title asc {t1}; title desc {t2}; created asc {ca}"
run(check, ("A", "B", "C", "original"))
