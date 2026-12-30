"""Many correct logins for ONE account at once (service account, load test) on 4 workers, against the same number for many accounts. Requests to other endpoints meanwhile."""
from lib import *
def p(n):
    v = V(n, 4); bad = []; e = v.user(); many = [v.user() for _ in range(20)]; res = {}
    v.code(e, "rightpass1")
    for name, us in (("many", many), ("one", [e])) * 2:
        t = time.monotonic(); lat = []
        def health():
            for _ in range(6): a = time.monotonic(); c = v.c.post("/password-recovery/none@example.com").status_code; lat.append(time.monotonic() - a); time.sleep(.1); 
            return 200 if c == 200 else c
        cs = burst([lambda u=u: v.code(u, "rightpass1") for u in (us * 80)[:80]] + [health]*3); d = time.monotonic() - t
        if set(cs) != {200}: bad.append(f"{name}: {({c: cs.count(c) for c in set(cs)})}")
        res.setdefault(name, []).append(f"{d:.1f}s (other request max {max(lat):.1f}s)")
    return bad, str(res)
run(p, VS + ["original"])
