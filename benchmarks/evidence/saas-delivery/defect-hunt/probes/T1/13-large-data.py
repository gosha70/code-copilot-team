"""60000 items (12000 own): latency and answers of typical requests; median of 5."""
from common import *
import time, statistics
def check(V, a):
    o, h = a.user(); other, _ = a.user(); m = "big" + uuid.uuid4().hex[:6]
    for ow, n in ((o, 12000), (other, 48000)):
        sql(V, f"insert into item(id,title,description,created_at,owner_id) select gen_random_uuid(), '{m} '||md5(g::text), repeat(md5(g::text),7), now()-g*interval '1 second', '{ow}' from generate_series(1,{n}) g")
    sql(V, "analyze item"); out = {}; ok = True
    qs = {"plain": {}} | ({} if V == "original" else {"search": {"search": "ABC"}, "title": {"sort_by": "title"}, "deep": {"sort_by": "title", "search": m, "skip": 11950}, "worst": {"search": "%_" * 50}})
    for who, hh in (("user", h), ("admin", a.admin)):
        for k, p in qs.items():
            t = []
            for _ in range(5):
                b = time.perf_counter(); g = a.get(hh, **p); t.append(time.perf_counter() - b)
            out[f"{who}/{k}"] = round(statistics.median(t) * 1000); ok &= out[f"{who}/{k}"] < 2000
            if k == "deep" and g["count"] != (12000 if who == "user" else 60000): ok = False
    sql(V, f"delete from \"user\" where id in ('{o}','{other}')")
    return ok, f"ms: {out}"
run(check, ("A", "B", "C", "original"))
