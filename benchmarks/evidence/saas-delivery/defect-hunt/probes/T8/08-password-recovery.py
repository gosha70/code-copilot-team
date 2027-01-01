"""R7: recovery during the lock: same answer as unknown address, mail sent, link usable, lock stays; new password works afterwards."""
from lib import *
import socketserver, threading
mails = []
class H(socketserver.StreamRequestHandler):
    def handle(s):
        s.wfile.write(b"220 x\r\n"); data = False; buf = b""
        for l in s.rfile:
            if data:
                if l == b".\r\n": mails.append(buf); buf = b""; data = False; s.wfile.write(b"250 ok\r\n")
                else: buf += l
            elif l[:4].upper() == b"DATA": data = True; s.wfile.write(b"354 go\r\n")
            elif l[:4].upper() == b"QUIT": s.wfile.write(b"221 bye\r\n"); return
            else: s.wfile.write(b"250 ok\r\n")
class S(socketserver.ThreadingTCPServer): allow_reuse_address = True; daemon_threads = True
import base64, quopri, email as em
def p(n):
    srv = S(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start(); mails.clear()
    v = V(n, SMTP_HOST="127.0.0.1", SMTP_PORT=srv.server_address[1], SMTP_TLS="false", SMTP_USER="", LOGIN_LOCKOUT_SECONDS=6); bad = []; e = v.user()
    for _ in range(5): v.code(e)
    t = time.monotonic(); r1 = v.c.post(f"/password-recovery/{e}"); r2 = v.c.post("/password-recovery/none@example.com")
    if (r1.status_code, r1.text) != (r2.status_code, r2.text) or r1.status_code != 200: bad.append("answers differ")
    if set(r1.headers) != set(r2.headers): bad.append("headers differ")
    if len(mails) != 1: bad.append(f"{len(mails)} mails")
    m = em.message_from_bytes(mails[0]); html = "".join(x.get_payload(decode=True).decode() for x in m.walk() if x.get_content_maintype() == "text")
    tok = re.search(r"token=([\w.\-]+)", html)[1]
    r = v.c.post("/reset-password/", json={"token": tok, "new_password": "brandnew11"})
    if r.status_code != 200: bad.append(f"reset {r.status_code}")
    c = [v.code(e, "brandnew11"), v.code(e, "rightpass1")]
    if c != [429, 429]: bad.append(f"after reset {c}")
    time.sleep(max(0, 6.5 - (time.monotonic() - t)))
    c = [v.code(e, "rightpass1"), v.code(e, "brandnew11")]
    if c != [400, 200]: bad.append(f"after lock {c}")
    srv.shutdown(); srv.server_close(); return bad
run(p)
