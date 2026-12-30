"""R2/R4/R6: right and wrong logins at once. After any 429 has been *answered*, no later login may get 200 or 400; no 5xx."""
from lib import *
import random
def p(n):
    v = V(n, 4); bad = []
    for k in range(5):
        e = v.user(); log = []
        def one(pw):
            time.sleep(random.random()*.3); t0 = time.monotonic(); c = v.code(e, pw); log.append((t0, time.monotonic(), c, pw))
        burst([lambda pw=pw: one(pw) for pw in ["wrongpass"]*30 + ["rightpass1"]*4])
        cs = [x[2] for x in log]
        if set(cs) - {200, 400, 429}: bad.append(f"codes {set(cs)}")
        first = min([x[1] for x in log if x[2] == 429], default=None)
        if first is None: bad.append("no lock at all")
        elif any(x[0] > first and x[2] != 429 for x in log): bad.append(f"round {k}: non-429 after the lock was seen")
        if v.code(e, "rightpass1") != 429: bad.append("not locked at the end")
        if cs.count(400) > 5 + 4*5: bad.append("too many 400")
    return bad
run(p)
