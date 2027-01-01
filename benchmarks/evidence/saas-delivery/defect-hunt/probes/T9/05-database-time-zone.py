# other time zones: the database runs in Asia/Kolkata / America/New_York (with DST change in the data) -> same moments, nothing skipped
from _lib import *
from datetime import datetime
def f(a):
    bad = []; uid, h = a.user()
    a.seed(uid, 11000, created="'2026-11-01T04:30:00Z'::timestamptz + i*interval '1.000123 second'")  # the hour that New York has twice, with page borders in it
    with a.db() as c: W = {str(x): t for x, t in c.execute("select id, created_at from item where owner_id=%s", (uid,))}
    try:
        for z in ("Asia/Kolkata", "America/New_York", "Pacific/Kiritimati"):
            with a.db() as c: c.execute(f"alter database {c.info.dbname} set timezone='{z}'"); c.execute("select pg_terminate_backend(pid) from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid()")
            r = a.export(h); R = rows(r.text)[1:]; ids = [x[0] for x in R]
            if len(ids) != len(W) or set(ids) != set(W): bad.append((z, len(ids), len(set(ids))))
            D = [datetime.fromisoformat(x[3]) for x in R]
            if any(d.tzinfo is None or W[i] != d for i, d in zip(ids, D)): bad.append((z, "moment"))
            if [x.timestamp() for x in D] != sorted([x.timestamp() for x in D], reverse=True): bad.append((z, "order"))
    finally:
        with a.db() as c: c.execute(f"alter database {c.info.dbname} reset timezone")
    return not bad, bad or f"3 zones, e.g. {R[0][3]}"
run(f)
