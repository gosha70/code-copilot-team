"""R1/R2 in the night when daylight saving time ends, database time zone Europe/Berlin (fake database clock, 25 Oct 2026 03:00 CEST -> 02:00 CET)."""
from lib import *
def p(n):
    v = V(n, fresh=True); v.fake_clock("Europe/Berlin"); v.start(); bad = []; info = []
    # control: an ordinary night
    e = v.user(); v.set_now("2026-10-20 02:50:00+02"); [v.code(e) for _ in range(5)]; r = v.login(e); info.append(f"ordinary night Retry-After {r.headers.get('retry-after')}")
    e = v.user(); v.set_now("2026-10-25 02:50:00+02"); c = [v.code(e) for _ in range(5)]; r = v.login(e)
    ra = int(r.headers.get("retry-after", -1)); info.append(f"last hour of summer time Retry-After {ra}")
    if not 890 <= ra <= 900: bad.append(f"lock set 02:50 CEST: Retry-After {ra}")
    v.set_now("2026-10-25 02:06:00+01"); r = v.login(e, "rightpass1")   # 16 minutes later
    if r.status_code != 200: bad.append(f"still {r.status_code} 16 min later, Retry-After {r.headers.get('retry-after')}")
    v.set_now("2026-10-25 02:06:30+01")
    e = v.user(); v.set_now("2026-10-25 02:30:00+02"); [v.code(e) for _ in range(4)]
    v.set_now("2026-10-25 02:31:00+01"); c = [v.code(e), v.code(e, "rightpass1")]   # 61 minutes later
    if c != [400, 200]: bad.append(f"4 failures, a 5th 61 min later: then right password -> {c[1]} (locked too early)")
    v.stop(); ctl("reset", n); return bad, "(" + ", ".join(info) + ")"
run(p)
