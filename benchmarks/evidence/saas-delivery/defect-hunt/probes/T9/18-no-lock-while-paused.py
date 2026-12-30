# operations: with a paused download the owner can change the table (ALTER TABLE needs no open transaction), and the token may expire/the user be deactivated without hurting the server
from _lib import *
def f(a):
    uid, h = a.user(); a.seed(uid, 30000, title="repeat('t',250)", desc="repeat('d',250)")
    k = a.raw(h); k.recv(2048); time.sleep(3)
    try:
        with a.db() as c: c.execute("set lock_timeout='3s'"); c.execute("alter table item add column probe int"); c.execute("alter table item drop column probe"); ddl = "ok"
    except Exception as e: ddl = str(e).splitlines()[0]
    r = a.http.delete(f"/users/{uid}", headers=a.admin); b = b""
    try:
        while not b.endswith(b"\r\n0\r\n\r\n"):
            x = k.recv(1 << 16)
            if not x: break
            b += x
    except OSError as e: pass
    tb = open(f"run/{a.v}.log").read().count("Traceback")
    return ddl == "ok" and r.status_code == 200 and tb == 0, f"DDL {ddl}, user deleted meanwhile {r.status_code}, rest of file {b.count(b't,ddd')} rows, regular end {b.endswith(b'0'+bytes([13,10,13,10]))}, tracebacks {tb}"
run(f)
