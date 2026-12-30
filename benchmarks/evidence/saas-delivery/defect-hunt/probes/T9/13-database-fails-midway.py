# database failure during a download. a) connections are cut while the client pauses, database is back at once: file is complete
# b) database refuses connections: the client must be able to see that the file is cut (no regular end), and the server recovers
from _lib import *
CUT = "select pg_terminate_backend(pid) from pg_stat_activity where datname=%s and pid<>pg_backend_pid()"
def drain(k):
    b = b""
    try:
        while not b.endswith(b"\r\n0\r\n\r\n"):
            x = k.recv(1 << 16)
            if not x: return b, "closed"
            b += x
    except OSError as e: return b, type(e).__name__
    return b, "regular end"
def f(a):
    uid, h = a.user(); a.seed(uid, 30000, title="repeat('t',250)", desc="repeat('d',250)"); db = f"v_{a.v.lower()}"
    with psycopg.connect(a.dsn.rsplit("/", 1)[0] + "/postgres", autocommit=True) as c:
        k = a.raw(h); b = k.recv(2048); time.sleep(1.5); c.execute(CUT, (db,)); x, e1 = drain(k); n1 = (b + x).count(b"t,ddd")
        k = a.raw(h); b = k.recv(2048); time.sleep(1.5)
        try:
            c.execute(f"alter database {db} allow_connections false"); c.execute(CUT, (db,)); x, e2 = drain(k); n2 = (b + x).count(b"t,ddd")
        finally: c.execute(f"alter database {db} allow_connections true")
    n3 = len(rows(a.export(h).text)) - 1
    ok = e1 == "regular end" and n1 >= 29900 and e2 != "regular end" and n2 < 30000 and n3 == 30000
    return ok, f"cut: {e1} {n1} rows; refused: {e2} after {n2} rows; afterwards {n3} rows"
run(f)
