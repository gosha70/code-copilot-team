"""R3: logins during the lock do not extend it; ends by itself; counting starts at zero; second lock as long as the first."""
from lib import *
def p(n):
    v = V(n, fresh=True); v.fake_clock(); v.start(); bad = []; e = v.user()
    for i in range(5): v.shift(i*170); v.code(e)          # last failure at 680
    for t in (681, 1000, 1400, 1570, 1577):
        v.shift(t); r = v.login(e, "rightpass1" if t % 2 else "wrongpass"); left = int(r.headers.get("retry-after", -1))
        if r.status_code != 429 or not 0 <= 1580 - t - left + 2 <= 5: bad.append(f"t={t}: {r.status_code} left={left}")
    v.shift(1582)                                         # over; the failures at 690..680 are partly younger than 900 s
    got = [v.code(e) for _ in range(5)] + [v.code(e)]
    if got != [400]*5 + [429]: bad.append(f"after lock {got}")
    v.shift(1582 + 905); got = [v.code(e) for _ in range(4)] + [v.code(e, "rightpass1")]
    if got != [400]*4 + [200]: bad.append(f"after 2nd lock {got}")
    v.stop(); ctl("reset", n); return bad
run(p)
