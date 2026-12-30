# R1: answers of POST/GET shares, idempotence, 404/400, admin as target and as sharer
from lib import *
def check(v):
    a = up(v); o, x, y = a.user(name="own"), a.user(name="x"), a.user(name="y"); i = o.item(); P = f"/items/{i}/shares"
    eq(o.get(P).json(), {"data": [], "count": 0}, "empty")
    for _ in range(3):
        r = o.share(i, x); eq((r.status_code, r.json()), (200, {"user_id": x.id, "email": x.email}), "share")
    r = a.admin.share(i, y); eq((r.status_code, r.json()), (200, {"user_id": y.id, "email": y.email}), "admin shares")
    g = o.get(P); eq(g.status_code, 200); j = g.json(); eq(j["count"], 2); eq(sorted(d["email"] for d in j["data"]), sorted([x.email, y.email])); eq(set(j), {"data", "count"}); eq(set(j["data"][0]), {"user_id", "email"})
    eq(a.admin.get(P).json(), j, "admin list")
    eq(o.share(i, "nobody-here@example.com").status_code, 404, "unknown"); eq(o.share(i, o).status_code, 400, "owner"); eq(a.admin.share(i, o).status_code, 400, "admin->owner")
    r = a.admin.share(i, a.admin); eq(r.status_code, 200, "admin shares to self"); eq(o.get(P).json()["count"], 3)
    ai = a.admin.item(); eq(a.admin.share(ai, a.admin).status_code, 400, "admin own item to self")
main(check)
