# R2: one list newest first, skip/limit/count over own+shared, no duplicates, admin sees each once; same created_at stays stable
from lib import *
def check(v):
    a = up(v); o1, o2, me, z = a.user(name="o1"), a.user(name="o2"), a.user(name="me"), a.user(name="z"); exp = []
    for k in range(24):
        w = [o1, me, o2][k % 3]; i = w.item(f"n{k}")
        if w is not me:
            if k % 4 == 3: continue
            w.share(i, me); w.share(i, z)
        else: w.share(i, z)
        exp.append(i)
    exp.reverse()
    def walk(u, step):
        out, s = [], 0
        while True:
            j = u.list(skip=s, limit=step); cnt = j["count"]; out += [d["id"] for d in j["data"]]
            if not j["data"]: return out, cnt
            s += step
    for step in (1, 5, 7, 100): eq(walk(me, step), (exp, len(exp)), f"pages of {step}")
    eq(me.list(limit=0), {"data": [], "count": len(exp)}, "limit 0"); eq(me.list(skip=1000), {"data": [], "count": len(exp)}, "skip past end")
    ids, cnt = walk(a.admin, 50); eq(len(ids), cnt); eq(len(set(ids)), cnt, "admin once")
    with db(v) as d: d.execute("update item set created_at='2026-01-01' where id = any(%s)", (exp,))
    got, c = walk(me, 3); eq(sorted(got), sorted(exp), "ties: every item exactly once"); eq(c, len(exp))
main(check)
