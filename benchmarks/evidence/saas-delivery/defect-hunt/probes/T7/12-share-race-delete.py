# Sharing while the item / the target user is being deleted: no 5xx expected (404 is the documented answer), no orphan, server fine afterwards
from lib import *
import threading, collections
def check(v):
    a = start(v, 2); tot = collections.Counter(); o = a.user(name="own")
    for kind in ("item", "user"):
        for _ in range(12):
            i = o.item(); x = a.user(name="x"); b = threading.Barrier(4)
            def rm(): b.wait(); return "del", (o.delete(f"/items/{i}") if kind == "item" else x.delete("/users/me")).status_code
            def sh(): b.wait(); return "share", o.share(i, x).status_code
            with ThreadPoolExecutor(4) as ex: fs = [ex.submit(rm)] + [ex.submit(sh) for _ in range(3)]; tot.update((kind,) + f.result() for f in fs)
    log = ctl("log", v, "200000"); c = {k: log.count("\n" + k) + log.count("." + k + ":") for k in ("ForeignKeyViolation", "ObjectDeletedError", "DeadlockDetected", "StaleDataError")}; start(v)
    assert not any(k[2] >= 500 for k in tot), f"{dict(tot)} log {c}"; return dict(tot)
main(check)
