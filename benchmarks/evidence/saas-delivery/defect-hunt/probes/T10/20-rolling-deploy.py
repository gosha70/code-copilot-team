"""R7: the old program keeps working on the upgraded database (rolling deploy), and the new one after downgrade + upgrade with a running server."""
from _lib import *
def al(name,*a): return subprocess.run(["bash","-c",f'eval "$({CTL} env {name})"; alembic {" ".join(a)}'],capture_output=True,text=True).returncode
def t(name, c):
    v=V(name); u=v.mk(); 
    # old code against the new database
    p=subprocess.Popen(["bash","-c",f'eval "$({CTL} env original)"; export DATABASE_URL="{v.dburl}" SMTP_HOST=; exec fastapi run --host 127.0.0.1 --port 18109 app/main.py'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    try:
        o=V(name,start=False); o.url="http://127.0.0.1:18109/api/v1"; o.c=httpx.Client(base_url=o.url,timeout=30,limits=httpx.Limits(max_keepalive_connections=0))
        for _ in range(60):
            try: o.c.get("/utils/health-check/").raise_for_status(); break
            except httpx.HTTPError: time.sleep(.3)
        o.h=v.h; w=o.mk(); c(o.req("PATCH",f"/users/{u['id']}",json={"full_name":"x"}).status_code==200 and o.req("DELETE",f"/users/{u['id']}").status_code==200,"old program fails on new tables")
    finally:
        os.killpg(p.pid,15); p.wait()
    c(al(name,"downgrade","fe56fa70289e")==0,"downgrade"); c(v.req("GET","/users/").status_code==200 and v.req("PATCH",f"/users/{w['id']}",json={"full_name":"y"}).status_code>=500,"table gone"); c(v.sql("select full_name from \"user\" where id=%s",w["id"])[0][0] is None,"change without record")
    c(al(name,"upgrade","head")==0,"upgrade"); c(v.req("PATCH",f"/users/{w['id']}",json={"full_name":"y"}).status_code==200 and len(v.recs())==1,"does not recover")
run(t)
