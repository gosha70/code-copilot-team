"""'Everything else stays as it is': API description of the existing paths and models, and answers of a scripted session, equal to original's."""
from _lib import *
import json, re
def session(name):
    v=V(name); out=[]; names={}
    def norm(s):
        s=re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+Z","TIME",s); return re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}",lambda m:names.setdefault(m[0],f"id{len(names)}"),s)
    def q(m,p,h=None,**k):
        r=v.req(m,p,h=h,**k); out.append((m,norm(p),r.status_code,norm(r.text))); return r
    a=q("POST","/users/",json={"email":"a@example.com","password":"password123","full_name":"A"}).json(); h=v.login("a@example.com","password123")
    q("POST","/users/",json={"email":"a@example.com","password":"password123"}); q("POST","/users/signup",json={"email":"b@example.com","password":"password123"})
    for b in ({"full_name":"AA"},{},{"email":"b@example.com"},{"email":None},{"is_active":None},{"password":None},{"password":"password999"},{"is_superuser":True},{"full_name":None},{"email":"A2@Example.com"},{"is_superuser":False},{"password":"password123"}): q("PATCH",f"/users/{a['id']}",json=b)
    i=q("POST","/items/",h=h,json={"title":"t"}).json(); q("GET","/items/",h=h); q("GET",f"/users/{a['id']}",h=h); q("GET","/users/me",h=h); q("GET","/users/",h=h); q("GET","/users/")
    q("PATCH","/users/me",h=h,json={"full_name":"M"}); q("PATCH","/users/me/password",h=h,json={"current_password":"password123","new_password":"password777"}); v.login("A2@example.com","password777")
    me=v.me()["id"]; q("DELETE",f"/users/{me}"); q("PATCH",f"/users/{me}",json={"full_name":"Root"}); q("GET","/users/me")
    q("DELETE",f"/users/{a['id']}"); q("DELETE",f"/users/{a['id']}"); q("GET",f"/items/{i['id']}"); q("GET","/users/"); q("GET","/items/"); q("GET","/users/me",h=h)
    return out, v.c.get("/openapi.json").json()
def sub(a,b,path=""):
    """differences of what a has in b"""
    if isinstance(a,dict) and isinstance(b,dict): return [d for k in a for d in (sub(a[k],b[k],f"{path}/{k}") if k in b else [f"{path}/{k} missing"])]
    return [] if a==b else [f"{path}: {str(a)[:80]} -> {str(b)[:80]}"]
base=session("original")
def t(name, c):
    s,o=session(name)
    for x,y in zip(base[0],s): c(x==y,f"{x} -> {y}")
    d=sub(base[1],o); c(not d,d); r=o["paths"]["/api/v1/admin-actions/"]; c(list(r)==["get"],list(r)); c.note(f"operationId {r['get']['operationId']}, new models {sorted(set(o['components']['schemas'])-set(base[1]['components']['schemas']))}")
run(t); ctl("stop","original")
