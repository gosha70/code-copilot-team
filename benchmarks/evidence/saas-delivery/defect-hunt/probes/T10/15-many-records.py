"""300 000 records: first and last page, speed, whole order."""
from _lib import *
def t(name, c):
    v=V(name); v.mk()
    v.sql("insert into adminaction (id,created_at,action,admin_id,admin_email,user_id,user_email,changed_fields) select gen_random_uuid(),created_at-g*interval '1 second',action,admin_id,admin_email,user_id,user_email,changed_fields from adminaction, generate_series(1,300000) g"); v.sql("analyze adminaction")
    for q in ("","?skip=299950"):
        ts=[]
        for _ in range(3): t0=time.time(); r=v.req("GET","/admin-actions/"+q); ts.append(time.time()-t0)
        c(r.status_code==200 and r.json()["count"]==300001,r.status_code); d=[x["created_at"] for x in r.json()["data"]]; c(d==sorted(d,reverse=True) and len(d)==(51 if q else 100),len(d)); c(min(ts)<1.5,f"{q} {min(ts):.2f}s"); c.note(f"{q or 'first page'} {min(ts)*1000:.0f} ms")
    ctl("reset",name)
run(t)
