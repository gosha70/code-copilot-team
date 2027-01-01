"""R6: users find and count only their own items; admin those of all; inactive, unknown and missing login."""
from common import *
def check(V, a):
    m = "acc" + uuid.uuid4().hex; bad = []
    (o1, h1), (o2, h2) = a.user(), a.user()
    [a.add(h1, f"{m} one {i}") for i in range(3)]; [a.add(h2, "two", f"x {m.upper()} {i}") for i in range(5)]
    for h, own, n in ((h1, {o1}, 3), (h2, {o2}, 5), (a.admin, {o1, o2}, 8)):
        for extra in ({}, dict(sort_by="title"), dict(sort_order="asc"), dict(limit=2), dict(limit=100, skip=n)):
            g = a.get(h, search=m, **extra)
            if g["count"] != n or not {i["owner_id"] for i in g["data"]} <= own: bad.append((extra, g["count"], n))
    for s in (o1, "x' or '1'='1", "%", "_"):
        if a.get(h2, search=s)["count"]: bad.append(("leak", s))
    if a.get(h1)["count"] != 3 or a.get(a.admin)["count"] != int(sql(V, "select count(*) from item")): bad.append("total count")
    if a.c.get(a.url + "/items/", params={"search": m}).status_code != 401: bad.append("no login")
    sql(V, f"update \"user\" set is_active=false where id='{o1}'")
    if a.raw(h1, search=m).status_code != 400: bad.append("inactive")
    sql(V, f"delete from \"user\" where id='{o2}'")
    if a.raw(h2, search=m).status_code != 404 or a.get(a.admin, search=m)["count"] != 3: bad.append("deleted user")
    return not bad, f"wrong: {bad}"
run(check)
