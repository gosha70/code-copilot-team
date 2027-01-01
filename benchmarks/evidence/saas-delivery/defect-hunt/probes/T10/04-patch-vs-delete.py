"""R4: one admin updates a user while another deletes it. A PATCH that answers 5xx must have left no 'updated' record. Repeated 60 times, 4 workers."""
from _lib import *
def t(name, c):
    v = V(name, workers=4); codes={}; bad=[]
    for i in range(60):
        u=v.mk(); uid=u["id"]
        fs=[lambda:("P",v.req("PATCH",f"/users/{uid}",json={"full_name":"new"}).status_code), lambda:("D",v.req("DELETE",f"/users/{uid}").status_code)]
        r=dict(par(fs)); k=(r["P"],r["D"]); codes[k]=codes.get(k,0)+1
        if name=="original": continue
        a=[x[0] for x in v.sql("select action from adminaction where user_id=%s",uid)]
        want=1+(r["P"]==200)+(r["D"]==200)
        if len(a)!=want: bad.append((r,sorted(a)))
    c(not bad, f"{len(bad)}x answer and records disagree, e.g. {bad[:1]}"); c.note(f"(PATCH, DELETE) codes {codes}")
run(t, ALL+["original"])
