"""Database default isolation level 'repeatable read': 30 simultaneous wrong logins; no 5xx expected, and the account must end up locked."""
from lib import *
def p(n):
    v = V(n, fresh=True); d = v.dsn.rsplit("/", 1)[1]; v.db(f"alter database {d} set default_transaction_isolation='repeatable read'"); v.start(2); e = v.user()
    c = burst([lambda: v.code(e)]*30); s = {x: c.count(x) for x in sorted(set(c))}; o = [v.code(e) for _ in range(6)]
    v.stop(); ctl("reset", n); bad = []
    if o[-1] != 429: bad.append(f"never locked {o}")
    if 500 in s: bad.append(f"{s}")
    return bad, f"{s} then {o}"
run(p)
