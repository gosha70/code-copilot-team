# 30 clients break off after the first bytes: server stops reading, keeps no connection, logs no traceback, memory returns
from _lib import *
import struct
def f(a):
    uid, h = a.user(); a.seed(uid, 60000, title="repeat('t',250)", desc="repeat('d',250)")
    for i in range(30):
        k = a.raw(h); k.recv(2048)
        if i % 2: k.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        k.close()
    time.sleep(3)
    with a.db() as c:
        q = "select max(query_start) from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid() and query like '%FROM item%'"
        x = c.execute(q).fetchone(); time.sleep(2); y = c.execute(q).fetchone()
    busy = a.conns("state<>'idle'"); tb = open(f"run/{a.v}.log").read().count("Traceback"); r = a.export(h)
    n = len(rows(r.text)) - 1
    return x == y and busy == 0 and tb == 0 and n == 60000, f"still reading={x != y}, busy connections {busy}, tracebacks {tb}, next export {n} rows"
run(f)
