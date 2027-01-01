"""R4: the database cannot save the record -> 5xx, nothing done (items too), service recovers; no welcome mail. And the reverse: action refused -> no record."""
from _lib import *
from _smtp import Smtp
def t(name, c):
    with Smtp() as s:
        v = V(name, SMTP_HOST="127.0.0.1", SMTP_PORT=s.port, SMTP_TLS="false")
        u = v.mk(full_name="old"); uid=u["id"]; hu=v.login(u["email"],"password123")
        for i in range(3): v.req("POST","/items/",h=hu,json={"title":f"i{i}"})
        for how,brk,fix in [("insert refused","create function no() returns trigger language plpgsql as $$ begin raise exception 'no'; end $$; create trigger no before insert on adminaction for each row execute function no()","drop function no cascade"),
                        ("table gone","alter table adminaction rename to gone","alter table gone rename to adminaction"),
                        ("refused at commit","create function no() returns trigger language plpgsql as $$ begin raise exception 'no'; end $$; create constraint trigger no after insert on adminaction deferrable initially deferred for each row execute function no()","drop function no cascade")]:
            n=len(v.recs()); before=v.sql('select * from "user" order by id'); mails=len(s.mails); v.sql(brk); em=newmail()
            rs=[v.req("POST","/users/",json={"email":em,"password":"password123"}), v.req("PATCH",f"/users/{uid}",json={"full_name":"new","password":"password999","email":newmail()}), v.req("DELETE",f"/users/{uid}")]
            c(all(r.status_code>=500 for r in rs), f"{how}: {[r.status_code for r in rs]}")
            c(v.req("PATCH",f"/users/{uid}",json={"full_name":"old"}).status_code==200, f"{how}: no-op patch")
            v.sql(fix)
            c(v.sql('select * from "user" order by id')==before and v.sql("select count(*) from item")[0][0]==3 and len(v.recs())==n, f"{how}: something was saved")
            if len(s.mails)!=mails: c.note(f"{how}: welcome mail sent though the call failed")
        for ev in ("insert","update","delete"):
            v.sql(f"create or replace function no() returns trigger language plpgsql as $$ begin raise exception 'no'; end $$; create trigger no before {ev} on \"user\" for each row execute function no()")
            n=len(v.recs())
            r={"insert":lambda:v.req("POST","/users/",json={"email":newmail(),"password":"password123"}),"update":lambda:v.req("PATCH",f"/users/{uid}",json={"full_name":"new"}),"delete":lambda:v.req("DELETE",f"/users/{uid}")}[ev]()
            c(r.status_code>=500 and len(v.recs())==n, f"user {ev} refused: {r.status_code}"); v.sql("drop function no cascade")
        c(v.sql("select count(*) from item")[0][0]==3,"items lost")
        c(v.req("DELETE",f"/users/{uid}").status_code==200 and v.recs()[0]["action"]=="deleted","recovers")
run(t)
