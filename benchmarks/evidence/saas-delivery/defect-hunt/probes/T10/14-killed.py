"""The server is killed (kill -9) while a creation waits for a slow mail server, and connections are terminated under load: user and record both or neither."""
from _lib import *
from _smtp import Smtp
import signal
def t(name, c):
    with Smtp(delay=3) as s:
        v=V(name,SMTP_HOST="127.0.0.1",SMTP_PORT=s.port,SMTP_TLS="false"); em=newmail(); out=[]
        def cr():
            try: out.append(v.req("POST","/users/",json={"email":em,"password":"password123"}).status_code)
            except httpx.HTTPError as e: out.append(type(e).__name__)
        th=threading.Thread(target=cr); th.start(); time.sleep(1.2); os.killpg(int(open(f"run/{name}.pid").read()),signal.SIGKILL); th.join(); time.sleep(.5)
    same=lambda: v.sql("select count(*) from \"user\" where email<>'admin@example.com'")[0][0]==v.sql("select count(*) from adminaction where action='created'")[0][0]
    c(same(),"killed: user and record differ"); c.note(f"killed: {out}")
    v=V(name,fresh=False,workers=2); stop=[False]
    def kill():
        with v.db() as d:
            d.execute("set application_name='probe'")
            while not stop[0]: d.execute("select pg_terminate_backend(pid) from pg_stat_activity where datname=current_database() and client_port is not null and application_name<>'probe'"); time.sleep(random.uniform(.1,.35))
    k=threading.Thread(target=kill,daemon=True); k.start(); rs=[]
    for _ in range(25): rs+=par([lambda:(lambda m:(m,v.req("POST","/users/",json={"email":m,"password":"password123"}).status_code))(newmail()) for _ in range(5)])
    stop[0]=True; k.join(); have={x[0] for x in v.sql("select email from \"user\"")}; rec={x[0] for x in v.sql("select user_email from adminaction")}
    c(have-{"admin@example.com"}==rec,"terminated: user and record differ"); c(all(m in have for m,x in rs if x==200),"200 without user"); c.note(f"terminated: 200 {sum(x==200 for _,x in rs)}, 5xx {sum(x>=500 for _,x in rs)}, 5xx but saved {sum(x>=500 and m in have for m,x in rs)}")
    c(v.req("GET","/admin-actions/").status_code==200,"does not recover")
run(t)
