# R6: delete item / user (self, admin; owner or reader) with shares; others' items stay; same email later gets nothing
from lib import *
def check(v):
    a = up(v)
    for mode in ("self", "admin"):
        rm = lambda u: u.delete("/users/me") if mode == "self" else a.admin.delete(f"/users/{u.id}")
        o, x, y = a.user(name="own"), a.user(name="x"), a.user(name="y"); i, i2 = o.item(), o.item(); xi = x.item()
        o.share(i, x); o.share(i, y); o.share(i2, y); x.share(xi, o); x.share(xi, y)
        eq(rm(x).status_code, 200, mode + " reader+owner"); eq(o.get(f"/items/{i}").status_code, 200); eq(o.get(f"/items/{xi}").status_code, 404); eq(o.get(f"/items/{i}/shares").json()["count"], 1); eq(o.list()["count"], 2)
        x2 = a.user(email=x.email); assert x2.id != x.id; eq(x2.list(), {"data": [], "count": 0}, "new user same mail"); eq(x2.get(f"/items/{i}").status_code, 403)
        eq(o.delete(f"/items/{i}").status_code, 200); eq(y.get(f"/items/{i}").status_code, 404); eq(y.list()["count"], 1)
        eq(rm(o).status_code, 200); eq(y.list()["count"], 0); eq(y.get("/users/me").status_code, 200)
    with db(v) as d: eq(d.execute("select count(*) from itemshare s left join item i on i.id=s.item_id left join \"user\" u on u.id=s.user_id where i.id is null or u.id is null").fetchone()[0], 0, "orphans")
main(check)
