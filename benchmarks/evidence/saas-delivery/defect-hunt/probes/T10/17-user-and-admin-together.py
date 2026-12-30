"""While an admin updates a user, the user edits the own account, adds items and logs in (2 processes): no lost update, no 5xx, records match."""
from _lib import *
def t(name, c):
    v=V(name,workers=2); o=name=="original"; codes={}
    for i in range(25):
        u=v.mk(full_name="0"); h=v.login(u["email"],"password123"); ne=newmail()
        r=[x.status_code for x in par([lambda:v.req("PATCH",f"/users/{u['id']}",json={"email":ne,"is_superuser":True}), lambda:v.req("PATCH","/users/me",h=h,json={"full_name":"mine"}),
           lambda:v.req("POST","/items/",h=h,json={"title":"t"}), lambda:v.req("PATCH",f"/users/{u['id']}",json={"password":"password999"}), lambda:v.req("GET","/users/me",h=h)])]
        x=v.req("GET",f"/users/{u['id']}").json(); c(r==[200]*5,r); c(x["email"]==ne and x["is_superuser"] and x["full_name"]=="mine",f"lost update {x}")
        try: v.login(ne,"password999")
        except httpx.HTTPError: c(False,"password lost")
        if not o:
            a=v.sql("select action,changed_fields,user_email from adminaction where user_id=%s order by created_at",u["id"]); c(sorted(sorted(x[1]) for x in a)==[[],["email","is_superuser"],["password"]],a)
run(t, ALL+["original"])
