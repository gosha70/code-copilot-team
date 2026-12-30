"""R1/R2 defaults: 5x400, then 429 (right and wrong password) with whole-second Retry-After; others unaffected; body of 400 as original."""
from lib import *
def p(n):
    v = V(n); bad = []; e, o = v.user(), v.user()
    rs = [v.login(e) for _ in range(5)]
    if [r.status_code for r in rs] != [400]*5: bad.append(f"first five {[r.status_code for r in rs]}")
    if {r.text for r in rs} != {'{"detail":"Incorrect email or password"}'}: bad.append("400 body changed")
    for pw in ("wrongpass", "rightpass1", ""*0 or "x"):
        r = v.login(e, pw); ra = r.headers.get("retry-after", "")
        if r.status_code != 429 or not re.fullmatch(r"\d+", ra) or not 890 <= int(ra) <= 900: bad.append(f"{pw}: {r.status_code} Retry-After={ra!r}")
    if v.code(o, "rightpass1") != 200 or v.code(o) != 400: bad.append("other account affected")
    if v.code("nobody@example.com") != 400: bad.append("unknown address")
    for _ in range(7): c = v.code("nobody@example.com")
    if c != 400: bad.append("unknown address gets locked")
    return bad
run(p)
