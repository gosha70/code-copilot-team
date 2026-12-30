"""R4: the connection to the database is lost (a) just before the COMMIT, (b) just after a successful COMMIT.
A call that answers 5xx must have left no record and no change."""
from _lib import *
from _dbproxy import DbProxy
def t(name, c):
    with DbProxy(15410) as p:
        v=V(name, DATABASE_URL=f"postgresql://postgres:changethis@127.0.0.1:{p.port}/v_{name.lower()}")
        for before in (True,False):
            for act in ("create","update","delete"):
                u=v.mk(full_name="old"); em=newmail(); n=v.sql("select count(*) from adminaction")[0][0] if name!="original" else 0
                p.arm(before)
                r={"create":lambda:v.req("POST","/users/",json={"email":em,"password":"password123"}),"update":lambda:v.req("PATCH",f"/users/{u['id']}",json={"full_name":"new"}),"delete":lambda:v.req("DELETE",f"/users/{u['id']}")}[act]()
                time.sleep(.2); fired=p.fired; p.heal()
                done=bool(v.sql({"create":f"select 1 from \"user\" where email='{em}'","update":f"select 1 from \"user\" where id='{u['id']}' and full_name='new'","delete":f"select 1 where not exists (select 1 from \"user\" where id='{u['id']}')"}[act]))
                k=v.sql("select count(*) from adminaction")[0][0]-n if name!="original" else int(done)
                w="before" if before else "after"
                c(fired, f"{w} {act}: proxy did not fire")
                c(done==(k==1), f"{w} {act}: change saved {done}, records {k}")
                if before: c(r.status_code>=500 and not done, f"{w} {act}: {r.status_code}, saved {done}")
                else: c.note(f'after {act}: {r.status_code}'); c(not(r.status_code>=500 and k), f"{w} COMMIT, {act}: answered {r.status_code}, but change and record are saved")
                for _ in range(20):
                    if v.req("GET","/users/me").status_code==200: break
                    time.sleep(.1)
run(t, ALL+["original"])
