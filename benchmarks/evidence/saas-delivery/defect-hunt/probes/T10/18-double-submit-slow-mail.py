"""An admin submits the same new user twice, 1 s apart, while the mail server needs 3 s. original answers the second with 400 at once.
Expected: 4xx for the second (the address is taken), one user, one record. 3 rounds."""
from _lib import *
from _smtp import Smtp
def t(name, c):
    with Smtp(delay=3) as s:
        v=V(name,SMTP_HOST="127.0.0.1",SMTP_PORT=s.port,SMTP_TLS="false")
        for _ in range(3):
            em=newmail(); T=[0]
            def two(): time.sleep(1); a=time.time(); r=v.req("POST","/users/",json={"email":em,"password":"password123"}); T[0]=time.time()-a; return r.status_code
            r=par([lambda:v.req("POST","/users/",json={"email":em,"password":"password123"}).status_code,two])
            n=v.sql("select count(*) from \"user\" where email=%s",em)[0][0]; k=1 if name=="original" else v.sql("select count(*) from adminaction where user_email=%s",em)[0][0]
            c(n==k==1,f"users {n} records {k}"); c(r[0]==200 and r[1] in (400,409),f"answers {r}, second after {T[0]:.1f}s")
run(t, ALL+["original"])
