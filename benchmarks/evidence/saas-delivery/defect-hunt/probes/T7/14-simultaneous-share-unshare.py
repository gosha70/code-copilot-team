# 12 simultaneous identical shares: all 200, one row. 6 simultaneous unshares: no 5xx, access gone. Reports how many said 200
from lib import *
import collections, threading
def check(v):
    a = start(v, 2); o, x = a.user(name="own"), a.user(name="x"); i = o.item(); S, D = collections.Counter(), collections.Counter()
    for _ in range(15):
        with ThreadPoolExecutor(12) as ex:
            S.update(r.status_code for r in ex.map(lambda _: o.share(i, x), range(12))); eq(o.get(f"/items/{i}/shares").json()["count"], 1); D.update(r.status_code for r in ex.map(lambda _: o.unshare(i, x), range(6)))
        eq(x.get(f"/items/{i}").status_code, 403)
    start(v); eq(set(S), {200}); assert set(D) <= {200, 404}, D; return f"unshare answers for 15 rounds: {dict(D)}"
main(check)
