"""Processes with different TZ and database time zones (named, POSIX offset) agree on the lock."""
from lib import *
def p(n):
    bad = []; v = V(n, fresh=True); d = v.dsn.rsplit("/", 1)[1]
    for dz, tz in (("America/St_Johns", "Asia/Tokyo"), ("<+03>-03", "America/New_York")):
        v.db(f"alter database {d} set timezone='{dz}'"); v.start(TZ="UTC"); e = v.user(); c = [v.code(e) for _ in range(3)]
        v.start(TZ=tz); c += [v.code(e) for _ in range(2)]; r = v.login(e, "rightpass1"); ra = int(r.headers.get("retry-after", -1))
        if c != [400]*5 or r.status_code != 429 or not 890 <= ra <= 900: bad.append(f"{dz}/{tz}: {c} {r.status_code} {ra}")
        v.db(f"alter database {d} set timezone='UTC'"); v.start(TZ=tz); ra = int(v.login(e).headers.get("retry-after", -1))
        if not 870 <= ra <= 900: bad.append(f"{dz}->UTC {ra}")
    v.stop(); ctl("reset", n); return bad
run(p)
