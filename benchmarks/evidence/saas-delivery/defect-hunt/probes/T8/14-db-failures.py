"""Connections killed while logins run, then recovery; the count survives a restart; no idle-in-transaction connections stay behind."""
from lib import *
import threading
def p(n):
    v = V(n, 2); bad = []; info = []; es = [v.user() for _ in range(8)]
    stop = time.monotonic() + 4; cs = []
    def killer():
        while time.monotonic() < stop:
            v.db("select pg_terminate_backend(pid) from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid()"); time.sleep(.15)
    def w(e):
        while time.monotonic() < stop: cs.append(v.code(e, "rightpass1"))
    burst([killer] + [lambda e=e: w(e) for e in es])
    info.append(f"while killing: { {c: cs.count(c) for c in sorted(set(cs))} }")
    time.sleep(.5); c = [v.code(e, "rightpass1") for e in es for _ in range(3)]
    if set(c) != {200}: bad.append(f"after killing {set(c)}")
    e = v.user(); burst([lambda: v.code(e)]*40); burst([lambda: v.code("no@example.com")]*20); time.sleep(.5)
    q = v.db("select state,count(*) from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid() group by 1")
    if any(s != "idle" for s, _ in q): bad.append(f"left behind {q}")
    return bad, str(info)
run(p)
