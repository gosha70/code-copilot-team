# 200 000 items, 100 000 shares (20 000 to one user): time of first page, deep page, single read, for reader and admin; original for comparison
from lib import *
import time
def check(v):
    a = start(v, fresh=True); o, x = a.user(name="own"), a.user(name="x")
    with db(v) as d:
        d.execute("""insert into "user"(id,email,is_active,is_superuser,hashed_password,created_at) select gen_random_uuid(),'bulk'||g||'@example.com',true,false,'h',now() from generate_series(1,2000) g""")
        d.execute("""insert into item(id,title,owner_id,created_at) select gen_random_uuid(),'t',u.id,now()-random()*interval '900 days' from (select id from "user" where email like 'bulk%') u, generate_series(1,100) g""")
        if v != "original":
            d.execute("insert into itemshare select id,%s from item order by random() limit 20000", (x.id,)); d.execute("""insert into itemshare select i.id,u.id from (select id,row_number() over(order by id) rn from item) i join (select id,row_number() over(order by id) rn from "user" where email like 'bulk%') u on (i.rn/3)%2000+1=u.rn limit 80000 on conflict do nothing""")
        d.execute("analyze")
    x.item(); res = {}
    for n, u, p in (("reader p1", x, {}), ("reader deep", x, {"skip": 15000}), ("reader 10000", x, {"limit": 10000}), ("admin p1", a.admin, {}), ("admin deep", a.admin, {"skip": 150000})):
        ts = []
        for _ in range(5): t = time.time(); u.list(**p); ts.append(time.time() - t)
        res[n] = round(sorted(ts)[2] * 1000)
    ctl("reset", v); start(v); assert max(res.values()) < 3000, res; return f"median ms {res}"
main(check, original=True)
