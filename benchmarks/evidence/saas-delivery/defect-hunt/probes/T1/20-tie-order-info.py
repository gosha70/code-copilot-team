"""Information, no requirement: order among items with the same created_at; is ascending the exact reverse of descending?"""
from common import *
def check(V, a):
    o, h = a.user(); insert(V, o, [("t", str(i), "timestamptz '2026-01-01'") for i in range(30)])
    d, s = ([i["id"] for i in a.get(h, sort_order=x)["data"]] for x in ("desc", "asc"))
    n = lambda l: "id asc" if l == sorted(l) else "id desc" if l == sorted(l, reverse=True) else "other"
    return True, f"desc: {n(d)}, asc: {n(s)}, exact reverse: {s == d[::-1]}"
run(check)
