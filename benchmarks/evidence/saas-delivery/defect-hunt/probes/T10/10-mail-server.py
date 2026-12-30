"""Creation while the mail server is dead, refusing, or slow (3 s): user, record and mail; other admins and the records page keep working; same address meanwhile."""
from _lib import *
from _smtp import Smtp
def t(name, c):
    o=name=="original"; recs=lambda i: 1 if o else len(v.recs(i))
    with Smtp(refuse=True) as s:
        v=V(name,SMTP_HOST="127.0.0.1",SMTP_PORT=s.port,SMTP_TLS="false"); u=v.mk(); c(recs(u["id"])==1 and s.conns>0,"refusing server")
    u=v.mk(); c(recs(u["id"])==1,"dead server")
    # an address the mail library cannot encode?
    em="jörg"+uuid.uuid4().hex[:6]+"@example.com"; r=v.req("POST","/users/",json={"email":em,"password":"password123"}); k=v.sql("select count(*) from \"user\" where email=%s",em)[0][0]
    a=k if o else v.sql("select count(*) from adminaction where user_email=%s",em)[0][0]; c.note(f"umlaut address {r.status_code}, saved {k}"); c((r.status_code==200)==(k==1)==(a==1),f"umlaut: {r.status_code} user {k} record {a}")
    with Smtp(delay=3) as s:
        v=V(name,fresh=False,SMTP_HOST="127.0.0.1",SMTP_PORT=s.port,SMTP_TLS="false"); em=newmail(); u=v.sql("select id from \"user\" where email<>'admin@example.com' limit 1")[0][0]; t0=time.time(); T={}
        def slow(): r=v.req("POST","/users/",json={"email":em,"password":"password123"}); T["create"]=time.time()-t0; return r.status_code
        def later(k,f):
            def g(): time.sleep(.8); a=time.time(); r=f(); T[k]=time.time()-a; return r.status_code
            return g
        r=par([slow,later("patch other",lambda:v.req("PATCH",f"/users/{u}",json={"full_name":"z"})),later("list",lambda:v.req("GET","/users/" if o else "/admin-actions/")),
               later("signup same address",lambda:v.req("POST","/users/signup",json={"email":em,"password":"password123"}))])
        n=v.sql("select count(*) from \"user\" where email=%s",em)[0][0]
        c(r[:3]==[200]*3 and r[3]>=400 and n==1,f"slow server {r}, users {n}"); c(T["patch other"]<1.5 and T["list"]<1.5,T); c(len([m for m in s.mails if em.encode() in m[0]])==1,"mails"); c.note(f"sign-up with same address: {r[3]} after {T['signup same address']:.1f}s")
run(t, ALL+["original"])
