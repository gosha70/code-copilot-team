"""As 10, the night when daylight saving time starts (29 Mar 2026, 02:00 CET -> 03:00 CEST)."""
from lib import *
def p(n):
    v = V(n, fresh=True); v.fake_clock("Europe/Berlin"); v.start(); bad = []
    e = v.user(); v.set_now("2026-03-29 01:50:00+01"); [v.code(e) for _ in range(5)]; r = v.login(e); ra = int(r.headers.get("retry-after", -1))
    if r.status_code != 429 or not 890 <= ra <= 900: bad.append(f"locked 01:50 CET: {r.status_code} Retry-After {ra}")
    v.set_now("2026-03-29 03:01:00+02"); r = v.login(e, "rightpass1"); ra = int(r.headers.get("retry-after", -1))
    if r.status_code != 429 or not 230 <= ra <= 250: bad.append(f"11 min later {r.status_code} Retry-After {ra}")
    v.set_now("2026-03-29 03:06:00+02")
    if v.code(e, "rightpass1") != 200: bad.append("not over after 16 min")
    e = v.user(); v.set_now("2026-03-29 01:55:00+01"); [v.code(e) for _ in range(4)]; v.set_now("2026-03-29 03:05:00+02"); c = [v.code(e), v.code(e, "rightpass1")]  # 10 min later
    if c != [400, 429]: bad.append(f"4 failures and a 5th 10 min later: no lock, right password -> {c[1]}")
    v.stop(); ctl("reset", n); return bad
run(p)
