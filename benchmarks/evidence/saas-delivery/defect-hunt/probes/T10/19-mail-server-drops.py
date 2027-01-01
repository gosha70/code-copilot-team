"""The mail server closes the connection in the middle, or the mail cannot be built: whatever the call answers, user and record agree with it."""
from _lib import *
import socketserver
class H(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(b"220 hi\r\n"); self.rfile.readline(); self.wfile.write(b"250 hi\r\n"); self.rfile.readline()
def t(name, c):
    s=socketserver.ThreadingTCPServer(("127.0.0.1",0),H); s.daemon_threads=True; threading.Thread(target=s.serve_forever,daemon=True).start()
    for how,env in (("drops",{}),("mail cannot be built",{"PROJECT_NAME":"two\nlines"})):
        v=V(name,SMTP_HOST="127.0.0.1",SMTP_PORT=s.server_address[1],SMTP_TLS="false",**env); em=newmail()
        r=v.req("POST","/users/",json={"email":em,"password":"password123"}).status_code; n=v.sql("select count(*) from \"user\" where email=%s",em)[0][0]; k=n if name=="original" else v.sql("select count(*) from adminaction where user_email=%s",em)[0][0]
        c(n==k==(1 if r==200 else 0),f"{how}: {r}, user {n}, record {k}"); c.note(f"{how}: {r}, user {n}")
    s.shutdown()
run(t, ALL+["original"])
