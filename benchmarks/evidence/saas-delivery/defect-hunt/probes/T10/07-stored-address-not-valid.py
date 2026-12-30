"""R4: accounts whose stored address the answer model refuses (made by SQL import or by the development route /private/users/, e.g. on a .local domain).
An update of such an account answers 5xx; then nothing may be saved. Deleting it and repairing the address must work."""
from _lib import *
def t(name, c):
    v=V(name); o=name=="original"
    n=lambda: 0 if o else v.sql("select count(*) from adminaction")[0][0]
    v.sql("insert into \"user\" (id,email,is_active,is_superuser,full_name,hashed_password) select gen_random_uuid(),'old'||g||'@corp.local',true,false,'old','x' from generate_series(1,3) g")
    ids=[str(x[0]) for x in v.sql("select id from \"user\" where email like 'old%' order by email")]
    v.req("POST","/private/users/",json={"email":"new@corp.local","password":"password123","full_name":"n"}); ids[0]=str(v.sql("select id from \"user\" where email='new@corp.local'")[0][0])
    k=n(); r=v.req("PATCH",f"/users/{ids[0]}",json={"is_active":False})
    saved=not v.sql(f"select is_active from \"user\" where id='{ids[0]}'")[0][0]
    c.note(f"deactivate: {r.status_code}, saved {saved}, records {n()-k}")
    if r.status_code>=500: c(not saved and n()==k, f"update answered {r.status_code} but is saved={saved} with {n()-k} record(s)")
    k=n(); r=v.req("PATCH",f"/users/{ids[1]}",json={"email":newmail()}); c(r.status_code==200 and (o or n()==k+1), f"repair {r.status_code}")
    k=n(); r=v.req("DELETE",f"/users/{ids[2]}"); c(r.status_code==200 and (o or n()==k+1), f"delete {r.status_code}")
    if not o: c(v.req("GET","/admin-actions/").status_code==200, "records cannot be read any more")
run(t, ALL+["original"])
