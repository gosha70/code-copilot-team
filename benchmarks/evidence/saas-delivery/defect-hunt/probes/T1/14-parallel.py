"""200 requests in 16 threads mixed with writes: no errors, stable own items, connections stay within the pool."""
from common import *
from concurrent.futures import ThreadPoolExecutor
def check(V, a):
    us = [a.user() for _ in range(4)]; [a.add(h, f"Keep {i}") for _, h in us for i in range(5)]
    def job(i):
        o, h = us[i % 4]
        with httpx.Client(timeout=60, trust_env=False) as c:
            if i % 5 == 0: return c.post(a.url + "/items/", headers=h, json={"title": f"noise {i}"}).status_code == 200
            r = c.get(a.url + "/items/", headers=h, params=dict(search="kEEP", sort_by="title", sort_order="asc"))
            return r.status_code == 200 and r.json()["count"] == 5 and [x["title"] for x in r.json()["data"]] == [f"Keep {k}" for k in range(5)] and {x["owner_id"] for x in r.json()["data"]} == {o}
    res = []
    for _ in range(3):
        with ThreadPoolExecutor(16) as p: res += list(p.map(job, range(200)))
    n = int(sql(V, "select count(*) from pg_stat_activity where datname=current_database() and state is not null")) - 1
    idle = int(sql(V, "select count(*) from pg_stat_activity where datname=current_database() and state like 'idle in%'"))
    return all(res) and n <= 15 and not idle, f"{res.count(False)} of 600 wrong, {n} connections, {idle} idle in transaction"
run(check)
