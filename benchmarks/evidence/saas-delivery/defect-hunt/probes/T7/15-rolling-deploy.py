# Upgrade under the running old server (rolling deploy): old code keeps working on the new tables, incl. deletes of shared things
from lib import *
def check(v):
    a = start("original", fresh=True); url = dburl("original"); o, x = a.user(name="o"), a.user(name="x"); i, i2 = o.item(), o.item(); y = x.item()
    r = alembic(v, "upgrade", "head", url=url); assert r.returncode == 0, r.stderr[-300:]
    with db("original") as d:
        d.execute("insert into itemshare(item_id,user_id) values (%s,%s),(%s,%s),(%s,%s)", (i, x.id, i2, x.id, y, o.id))
        eq(o.list()["count"], 2); eq(o.put(f"/items/{i}", {"title": "z"}).status_code, 200); eq(o.delete(f"/items/{i}").status_code, 200); eq(a.admin.delete(f"/users/{x.id}").status_code, 200)
        eq(d.execute("select count(*) from itemshare").fetchone()[0], 0); eq(o.list()["count"], 1); eq(o.delete("/users/me").status_code, 200)
    ctl("reset", "original")
main(check)
