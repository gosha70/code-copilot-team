"""R6: 60 simultaneous wrong logins on 4 workers: exactly 5 answers 400, the rest 429. Three rounds, plus the 5th slot split over a restart."""
from lib import *
def p(n):
    v = V(n, 4); bad = []; info = []
    for k in range(3):
        e = v.user(); rs = burst([lambda: v.login(e)]*60); c = [r.status_code for r in rs]
        info.append(f"{c.count(400)}x400/{c.count(429)}x429")
        if (c.count(400), c.count(429)) != (5, 55): bad.append(f"round {k}: {({x: c.count(x) for x in set(c)})}")
        if any(not 1 <= int(r.headers["retry-after"]) <= 900 for r in rs if r.status_code == 429): bad.append("retry-after")
    e = v.user(); a = [v.code(e) for _ in range(3)]; v.start(2); a += [v.code(e) for _ in range(3)]; v.start(2); a.append(v.code(e, "rightpass1"))
    if a != [400]*5+[429]*2: bad.append(f"restart {a}")
    return bad, " ".join(info)
run(p)
