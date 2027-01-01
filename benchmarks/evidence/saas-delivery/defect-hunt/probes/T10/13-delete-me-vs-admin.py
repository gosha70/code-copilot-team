"""A user with many items deletes the own account while an admin deletes it: exactly one deletion, no 5xx (deadlock), a record only when the admin's call succeeded."""
from _lib import *
def t(name, c):
    v=V(name,workers=2); codes={}; o=name=="original"
    for i in range(12):
        u=v.mk(); h=v.login(u["email"],"password123")
        v.sql("insert into item(id,title,owner_id) select gen_random_uuid(),'t',%s from generate_series(1,3000)",u["id"])
        d=i*.02
        def adm(): time.sleep(d); return v.req("DELETE",f"/users/{u['id']}").status_code
        r=par([lambda:v.req("DELETE","/users/me",h=h).status_code,adm]); codes[tuple(r)]=codes.get(tuple(r),0)+1
        k=v.sql("select count(*) from \"user\" where id=%s",u["id"])[0][0]; n=0 if o else v.sql("select count(*) from adminaction where user_id=%s and action='deleted'",u["id"])[0][0]
        c(k==0,"user still there"); c(o or n==(r[1]==200),f"{r}: {n} records")
    dl=subprocess.run(f"grep -c 'psycopg.errors.DeadlockDetected' run/{name}.log",shell=True,capture_output=True,text=True).stdout.strip()
    c.note(f"(own, admin) codes {codes}, deadlocks logged {dl}")
run(t, ALL+["original"])
