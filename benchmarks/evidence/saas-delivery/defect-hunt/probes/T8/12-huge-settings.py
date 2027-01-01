"""R5: 'whole numbers of 1 or more': very large numbers ('for ever')."""
from lib import *
def p(n):
    bad = []; info = []
    for k in ("LOGIN_FAILURE_WINDOW_SECONDS", "LOGIN_LOCKOUT_SECONDS"):
        for x in (3153600000, 99999999999, 10**15):   # 100 years, 3170 years, more
            try: v = V(n, **{k: x})
            except RuntimeError: info.append(f"{k}={x} refused at start"); continue
            e = v.user(); c = [v.code(e) for _ in range(6)]
            if c != [400]*5+[429]: bad.append(f"{k}={x}: {c}")
    v = V(n, LOGIN_MAX_FAILED_ATTEMPTS=10**12); e = v.user(); c = [v.code(e) for _ in range(7)]
    if c != [400]*7: bad.append(f"max huge {c}")
    return bad, " ".join(info)
run(p)
