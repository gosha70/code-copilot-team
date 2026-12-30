"""R6: records of admins and users changed, demoted, deleted, address reused; administrator editing the own account through /users/{id}."""
from _lib import *
def t(name, c):
    v=V(name); a2=v.mk(is_superuser=True); h2=v.login(a2["email"],"password123"); a3=v.mk(is_superuser=True); h3=v.login(a3["email"],"password123")
    u=v.mk(h=h2); v.req("PATCH",f"/users/{u['id']}",h=h3,json={"full_name":"x"})
    snap={x["id"]:x for x in v.recs()}
    ne=newmail(); r=v.req("PATCH",f"/users/{a2['id']}",h=h2,json={"email":ne,"full_name":"me"}); x=v.recs()[0]
    c(r.status_code==200 and x["admin_id"]==a2["id"]==x["user_id"] and x["user_email"]==ne and sorted(x["changed_fields"])==["email","full_name"], f"self edit {x}")
    c.note("admin_email of own address change: "+("old" if x["admin_email"]==a2["email"] else "new" if x["admin_email"]==ne else "?"))
    y=v.mk(h=h2); c(v.recs(y["id"])[0]["admin_email"]==ne,"new address in later record")
    r=v.req("PATCH",f"/users/{a2['id']}",h=h2,json={"is_superuser":False}); c(r.status_code==200 and v.recs()[0]["changed_fields"]==["is_superuser"],"self demotion")
    c(v.req("GET","/admin-actions/",h=h2).status_code==403 and v.req("PATCH",f"/users/{u['id']}",h=h2,json={"full_name":"q"}).status_code==403,"demoted admin still allowed")
    r=v.req("PATCH",f"/users/{a3['id']}",h=h3,json={"is_active":False}); c(r.status_code==200 and v.req("GET","/admin-actions/",h=h3).status_code in (400,401,403),"inactive")
    for i in (a2,a3,u): c(v.req("DELETE",f"/users/{i['id']}").status_code==200,"delete admin")
    w=v.mk(ne); v.req("DELETE",f"/users/{w['id']}")
    now={x["id"]:x for x in v.recs()}; c(all(now.get(k)==x for k,x in snap.items()),"old records changed"); c(len(now)==len(snap)+3+1+3+2-0,f"count {len(now)-len(snap)}")
    c(v.req("GET","/admin-actions/",h=h2).status_code in (403,404,401),"deleted admin can read")
run(t)
