"""R2: server in Asia/Kolkata, database in America/St_Johns: created_at as the API gives it, occurred_at the right instant with a zone."""
from lib import *
from datetime import datetime, timezone
def f(v):
    rc = Receiver(); a = App(v, settings={**on(rc.url), "TZ": "Asia/Kolkata", "PGTZ": "America/St_Johns"}); a.psql("select 1"); bad = []
    t0 = datetime.now(timezone.utc); it = a.create("x"); st, u, _ = a.call("PUT", f"/items/{it['id']}", {"title": "y"}); g = a.call("GET", f"/items/{it['id']}")[1]; a.call("DELETE", f"/items/{it['id']}"); t1 = datetime.now(timezone.utc)
    rs = {r.json["event"]: r.json for r in rc.wait(3, 5, .3)}
    for e, w in (("item.created", it), ("item.updated", u), ("item.deleted", g)):
        o = datetime.fromisoformat(rs[e]["occurred_at"])
        if rs[e]["item"] != w or o.tzinfo is None or not t0 <= o <= t1: bad.append((rs[e], w))
    return not bad, f"created_at {it['created_at']}, occurred_at {rs['item.created']['occurred_at']}; {bad}"
run(f)
