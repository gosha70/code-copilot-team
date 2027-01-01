"""R5: order, count, skip and limit limits, huge skip, permissions, stable pages, equal timestamps, no way to change records."""
from _lib import *
def t(name, c):
    v = V(name); 
    ids = [v.mk()["id"] for _ in range(7)]
    r = v.req("GET","/admin-actions/").json()
    c([x["user_id"] for x in r["data"]]==ids[::-1] and r["count"]==7, "order")
    r = v.req("GET","/admin-actions/?skip=2&limit=3").json()
    c([x["user_id"] for x in r["data"]]==ids[::-1][2:5] and r["count"]==7, "page")
    for q,code in [("skip=-1",422),("limit=0",422),("limit=101",422),("limit=-1",422),("limit=100",200),("limit=1",200),("skip=0",200),("skip=abc",422),("limit=1.5",422),
                   ("skip=7",200),(f"skip={2**31}",200),(f"skip={2**63-1}",200),(f"skip={2**63}",200),(f"skip={10**30}",200),(f"limit={2**70}",422),("skip=1&limit=100",200)]:
        r = v.req("GET","/admin-actions/?"+q); ok = r.status_code==code
        if code==200 and ok: ok = r.json()["count"]==7
        c(ok, f"{q}: {r.status_code}")
    u = v.mk(); hu = v.login(u["email"],"password123")
    for q in ("","?limit=0"):
        c(v.req("GET","/admin-actions/"+q,h=hu).status_code==403, "403 "+q); c(v.req("GET","/admin-actions/"+q,h={}).status_code==401, "401 "+q)
    rid = v.recs()[0]["id"]; n=len(v.recs())
    for m in ("POST","PUT","PATCH","DELETE"):
        for p in ("/admin-actions/",f"/admin-actions/{rid}"):
            r = v.req(m,p,json={"action":"x"}); c(r.status_code>=400, f"{m} {p} {r.status_code}")  # unknown paths give 500 here also in original: its frontend folder is missing
    c(len(v.recs())==n,"records changed")
    # equal times: pages must neither repeat nor lose a record. 250 copies via SQL
    v.sql("insert into adminaction (id,created_at,action,admin_id,admin_email,user_id,user_email,changed_fields) select gen_random_uuid(),'2026-01-01T00:00Z',action,admin_id,admin_email,user_id,user_email,changed_fields from adminaction, generate_series(1,40)")
    al=[x["id"] for x in v.recs()]; cnt=v.req("GET","/admin-actions/").json()
    c(len(al)==len(set(al))==cnt["count"] and len(cnt["data"])==100, f"paging {len(al)} {len(set(al))} {cnt['count']}")
run(t)
