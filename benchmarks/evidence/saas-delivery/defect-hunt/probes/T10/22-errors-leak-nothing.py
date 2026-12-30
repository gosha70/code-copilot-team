"""200 calls that fail in the database (null address, NUL character) leave no connection, transaction or lock behind."""
from _lib import *
def t(name, c):
    v=V(name); u=v.mk()["id"]
    with ThreadPoolExecutor(6) as ex: r=set(ex.map(lambda i:v.req("PATCH",f"/users/{u}",json=[{"email":None},{"full_name":"a\x00"},{"is_active":None},{"password":None}][i%4]).status_code,range(200)))
    c(r=={500},r); k=v.sql("select count(*), count(*) filter (where state like 'idle in%%') from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid()")[0]
    c(k[0]<=15 and k[1]==0,f"connections {k}"); t0=time.time(); c(v.req("PATCH",f"/users/{u}",json={"full_name":"ok"}).status_code==200 and time.time()-t0<2 and len(v.recs(u))==2,"afterwards")
run(t)
