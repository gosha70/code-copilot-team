# R5: only own items, admin too; an export cannot be widened by query parameters
from _lib import *
def f(a):
    u1, h1 = a.user(); u2, h2 = a.user(); us, hs = a.user(is_superuser=True); bad = []
    for u, t in ((u1, "one"), (u2, "two"), (us, "sup")): a.seed(u, 1500, title=f"'{t}'")
    for h, t in ((h1, "one"), (h2, "two"), (hs, "sup")):
        for q in ("", f"?owner_id={u1}&limit=5&skip=3"):
            R = rows(a.http.get("/items/export" + q, headers=h).text)[1:]
            if {x[1] for x in R} != {t} or len(R) != 1500: bad.append((t, q, len(R), {x[1] for x in R}))
    R = rows(a.export(a.admin).text)[1:]
    with a.db() as c: n = c.execute("select count(*) from item i join \"user\" u on u.id=i.owner_id where u.email='admin@example.com'").fetchone()[0]
    if len(R) != n: bad.append(("admin", len(R), n))
    return not bad, bad or "all users incl. administrators see their own only"
run(f)
