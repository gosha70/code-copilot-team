# R2, R4: order and moment equal the list, incl. whole seconds, years far away and NULL dates
from _lib import *
from datetime import datetime
def f(a):
    uid, h = a.user(); a.seed(uid, 2500)
    a.seed(uid, 5, created="date_trunc('second', now()) + i*interval '1 hour'"); a.seed(uid, 5, created="'0002-01-01 00:00:00+00'::timestamptz + i*interval '1 second'"); a.seed(uid, 5, created="'9998-12-31 00:00:00+00'::timestamptz + i*interval '1 microsecond'")
    a.seed(uid, 1, created="null")
    J = a.jlist(h); R = rows(a.export(h).text)[1:]; bad = []
    if [x[0] for x in R] != [j["id"] for j in J]: bad.append("order/ids differ")
    for x, j in zip(R, J):
        if j["created_at"] is None:
            if x[3] != "": bad.append((x[3], None))
        else:
            d = datetime.fromisoformat(x[3])
            if d.tzinfo is None or d != datetime.fromisoformat(j["created_at"]): bad.append((x[3], j["created_at"]))
    return not bad, bad[:3] or f"{len(R)} rows equal; {R[-1][3]} vs {J[-1]['created_at']}"
run(f)
