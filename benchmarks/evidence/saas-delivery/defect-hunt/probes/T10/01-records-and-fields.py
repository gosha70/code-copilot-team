"""R1-R3: a record per action, right fields, changed_fields for many kinds of update, refused and failed calls, no secrets."""
from _lib import *
import datetime as dt
KEYS = {"id","created_at","action","admin_id","admin_email","user_id","user_email","changed_fields"}
def t(name, c):
    v = V(name); me = v.me()
    c(v.req("GET","/admin-actions/").json() == {"data": [], "count": 0}, "initial admin or empty list wrong")
    u = v.mk("Mixed.Case@EXAMPLE.com", full_name="Zoë"); uid = u["id"]
    r = v.recs(uid)
    c(len(r) == 1 and set(r[0]) == KEYS, f"create record {r}")
    r = r[0]
    c(r["action"]=="created" and r["admin_id"]==me["id"] and r["admin_email"]==me["email"] and r["user_email"]==u["email"] and r["changed_fields"]==[], r)
    age = dt.datetime.now(dt.UTC) - dt.datetime.fromisoformat(r["created_at"])
    c(abs(age.total_seconds()) < 20, f"created_at {r['created_at']}")
    e1 = u["email"]; e2 = newmail()
    cases = [
      ({}, None), ({"full_name":"Zoë"}, None), ({"email":e1}, None), ({"email":"Mixed.Case@Example.COM"}, None),
      ({"is_active":True,"is_superuser":False,"email":e1,"full_name":"Zoë"}, None), ({"is_active":"true"}, None),
      ({"full_name":"Zoe\u0308"}, ["full_name"]), ({"full_name":""}, ["full_name"]), ({"full_name":None}, ["full_name"]), ({"full_name":None}, None),
      ({"email":"mixed.case@example.com"}, ["email"]),
      ({"email":e2,"is_active":False,"full_name":"n"}, ["email","is_active","full_name"]),
      ({"email":e2,"is_active":True,"full_name":"n"}, ["is_active"]),
      ({"password":"password123"}, ["password"]), ({"password":"newpassword9","full_name":"n"}, ["password"]),
      ({"is_superuser":True,"password":"newpassword9"}, ["password","is_superuser"]), ({"is_superuser":False}, ["is_superuser"]),
      ({"hashed_password":"x","id":str(uuid.uuid4()),"unknown":1}, None),
    ]
    for body, want in cases:
        n = len(v.recs()); r = v.req("PATCH", f"/users/{uid}", json=body)
        a = v.recs()
        if want is None: c(r.status_code==200 and len(a)==n, f"{body}: {r.status_code}, {len(a)-n} records")
        else:
            c(r.status_code==200 and len(a)==n+1 and a[0]["action"]=="updated" and sorted(a[0]["changed_fields"])==sorted(want) and a[0]["user_email"]==r.json()["email"], f"{body}: {r.status_code} {a[0]}")
    # refused or failing
    other = v.mk(); hu = v.login(other["email"], "password123"); n = len(v.recs())
    for m,p,h,b,codes in [
      ("POST","/users/",None,{"email":e2,"password":"password123"},(400,)), ("POST","/users/",None,{"email":"bad","password":"password123"},(422,)),
      ("POST","/users/",hu,{"email":newmail(),"password":"password123"},(403,)), ("POST","/users/",{},{"email":newmail(),"password":"password123"},(401,)),
      ("POST","/users/",None,{"email":newmail(),"password":"password123","full_name":"a\x00b"},(500,)),
      ("PATCH",f"/users/{uid}",None,{"email":other["email"]},(409,)), ("PATCH",f"/users/{uuid.uuid4()}",None,{"full_name":"x"},(404,)),
      ("PATCH",f"/users/{uid}",hu,{"full_name":"x"},(403,)), ("PATCH",f"/users/{uid}",None,{"password":"short"},(422,)),
      ("PATCH",f"/users/{uid}",None,{"email":None},(500,422)), ("PATCH",f"/users/{uid}",None,{"is_active":None,"full_name":"q"},(500,422)),
      ("PATCH",f"/users/{uid}",None,{"password":None},(500,422,200)), ("PATCH",f"/users/{uid}",None,{"full_name":"a\x00b"},(500,422)),
      ("DELETE",f"/users/{uuid.uuid4()}",None,None,(404,)), ("DELETE",f"/users/{me['id']}",None,None,(403,)), ("DELETE",f"/users/{uid}",hu,None,(403,)),
      ("DELETE","/users/me",None,None,(403,)),
    ]:
        r = v.req(m,p,h=h,json=b)
        c(r.status_code in codes and len(v.recs())==n, f"{m} {p} {b}: {r.status_code}, {len(v.recs())-n} records")
    # own account
    v.req("PATCH","/users/me",json={"full_name":"Boss"}); v.req("PATCH","/users/me/password",json={"current_password":"changethis","new_password":"changethis2"})
    httpx.post(v.url+"/users/signup",json={"email":newmail(),"password":"password123"})
    v.req("PATCH","/users/me",h=hu,json={"full_name":"Boss"}); r=v.req("DELETE","/users/me",h=hu)
    c(r.status_code==200 and len(v.recs())==n, "own account actions leave a record")
    # delete
    r = v.req("DELETE",f"/users/{uid}"); a = v.recs()
    c(r.status_code==200 and len(a)==n+1 and a[0]["action"]=="deleted" and a[0]["user_email"]==e2 and a[0]["changed_fields"]==[], a[0])
    c(v.req("DELETE",f"/users/{uid}").status_code==404 and len(v.recs())==n+1, "2nd delete")
    # secrets: no table but user holds a password or hash
    dump = subprocess.run(["docker","exec","hunt-T10","pg_dump","-U","postgres","--data-only","--exclude-table=user",f"v_{name.lower()}"],capture_output=True,text=True).stdout
    c("adminaction" in dump, "dump empty")
    for s in ("password123","newpassword9","argon2","changethis"): c(s not in dump, f"secret {s} in database")
run(t)
