"""R1/R2/R4 with 4 processes: same delete 6x, same create 6x, same update 6x, swap of values: records match answers exactly."""
from _lib import *
def t(name, c):
    v=V(name,workers=4)
    for i in range(12):
        u=v.mk(); uid=u["id"]
        r=[x.status_code for x in par([lambda:v.req("PATCH",f"/users/{uid}",json={"full_name":"same","is_active":False}) for _ in range(6)])]
        a=[x for x in v.recs(uid) if x["action"]=="updated"]; c(r==[200]*6 and len(a)==1, f"same update {r}, {len(a)} records")
        r=[x.status_code for x in par([lambda k=k:v.req("PATCH",f"/users/{uid}",json={"full_name":f"n{k%2}"}) for k in range(6)])]
        a=[x for x in v.recs(uid) if x["action"]=="updated"]; c(r==[200]*6 and 2<=len(a)<=7, f"mixed update {r} {len(a)}")
        r=sorted(x.status_code for x in par([lambda:v.req("DELETE",f"/users/{uid}") for _ in range(6)]))
        a=[x for x in v.recs(uid) if x["action"]=="deleted"]; c(r==[200]+[404]*5 and len(a)==1, f"same delete {r}, {len(a)} records")
        em=newmail(); r=sorted(x.status_code for x in par([lambda:v.req("POST","/users/",json={"email":em,"password":"password123"}) for _ in range(6)]))
        a=v.sql("select count(*) from adminaction where user_email=%s",em)[0][0]; c(r.count(200)==1 and a==1, f"same create {r}, {a} records")
        us=[v.mk()["id"] for _ in range(4)]; em=newmail()
        r=sorted(x.status_code for x in par([lambda u=u:v.req("PATCH",f"/users/{u}",json={"email":em}) for u in us]))
        a=v.sql("select count(*) from adminaction where user_email=%s",em)[0][0]; c(r.count(200)==1 and a==1, f"same address {r}, {a} records")
    al=v.recs(); c(al==sorted(al,key=lambda x:x["created_at"],reverse=True),"order")
run(t)
