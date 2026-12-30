# R5: ending access, at once, over 3 worker processes; re-share works; second DELETE 404
from lib import *
def check(v):
    a = start(v, 3); o, x, y = a.user(name="own"), a.user(name="x"), a.user(name="y"); mine = x.item("mine"); i = o.item()
    for _ in range(25):
        eq(o.share(i, x).status_code, 200); o.share(i, y); eq(x.get(f"/items/{i}").status_code, 200); eq(x.list()["count"], 2)
        eq(o.unshare(i, x).status_code, 200); eq(x.get(f"/items/{i}").status_code, 403); j = x.list(); eq((j["count"], [d["id"] for d in j["data"]]), (1, [mine])); eq(o.unshare(i, x).status_code, 404, "again")
        eq(y.get(f"/items/{i}").status_code, 200, "other reader keeps access")
    eq(o.unshare(i, o).status_code, 404, "owner as target"); eq(a.admin.unshare(i, y).status_code, 200, "admin takes away")
    j = a.user(name="p"); k = j.item(); j.share(k, x); eq(o.unshare(k, x).status_code, 403, "owner of another item")
    ctl("stop", v); start(v)
main(check)
