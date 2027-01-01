"""The database connection is lost while the welcome mail (with the password) is on its way: call, user, record and mail should agree. 3 rounds."""
from _lib import *
from _smtp import Smtp
def t(name, c):
    with Smtp(delay=1.5) as s:
        v=V(name,SMTP_HOST="127.0.0.1",SMTP_PORT=s.port,SMTP_TLS="false")
        for _ in range(3):
            em=newmail()
            def kill(): time.sleep(.9); v.sql("select pg_terminate_backend(pid) from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid() and client_port is not null")
            r,_=par([lambda:v.req("POST","/users/",json={"email":em,"password":"password123"}).status_code,kill]); time.sleep(.2)
            n=v.sql("select count(*) from \"user\" where email=%s",em)[0][0]; k=n if name=="original" else v.sql("select count(*) from adminaction where user_email=%s",em)[0][0]; m=len([x for x in s.mails if em.encode() in x[0]])
            c(n==k,"user and record differ"); c(m==n,f"answer {r}: {m} mail(s) with credentials sent, but {n} users exist")
run(t, ALL+["original"])
