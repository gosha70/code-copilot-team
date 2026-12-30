# One big page: 70 000 items, limit=100000, for administrator / owner / reader (today's server answers it)
from lib import *
import time
def check(v):
    a = start(v, fresh=True); o, x = a.user(name="own"), a.user(name="x"); N = 70000
    with db(v) as d:
        d.execute("insert into item(id,title,owner_id,created_at) select gen_random_uuid(),'t',%s,now()-g*interval '1 s' from generate_series(1,%s) g", (o.id, N))
        if v != "original": d.execute("insert into itemshare(item_id,user_id) select id,%s from item", (x.id,))
        d.execute("analyze")
    res = []; bad = []
    for n in (60000, 100000):
        for name, u in (("admin", a.admin), ("owner", o)) + ((("reader", x),) if v != "original" else ()):
            if n == 60000 and name != "admin": continue
            t = time.time(); r = u.get("/items/", params={"limit": n}); s = f"{name} limit={n}: {r.status_code}"
            if r.status_code == 200: k = len(r.json()["data"]); s += f" {k} items {time.time()-t:.1f}s"; ok = k == min(n, N)
            else: ok = False
            res.append(s); ok or bad.append(s)
    ctl("reset", v); start(v)
    assert not bad, f"{bad}; all: {res}"
    return "; ".join(res)
main(check, original=True)
