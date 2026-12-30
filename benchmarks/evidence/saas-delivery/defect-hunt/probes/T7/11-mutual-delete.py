# R6: two colleagues who shared an item with each other are deleted at the same moment (original: same without shares)
from lib import *
import threading, collections
def check(v):
    a = start(v, 2); tot = collections.Counter(); ROUNDS = 8
    for how in ("self", "admin"):
        for _ in range(ROUNDS):
            p, q = a.user(name="p"), a.user(name="q"); pi, qi = [p.item() for _ in range(3)], [q.item() for _ in range(3)]
            if v != "original":
                for i in pi: p.share(i, q)
                for i in qi: q.share(i, p)
            b = threading.Barrier(2)
            def rm(u): b.wait(); return (u.delete("/users/me") if how == "self" else a.admin.delete(f"/users/{u.id}")).status_code
            with ThreadPoolExecutor(2) as ex: tot.update((how, s) for s in ex.map(rm, (p, q)))
    dl = ctl("log", v, "100000").count("DeadlockDetected"); start(v)
    eq({k for k in tot if k[1] != 200}, set(), f"{dict(tot)}, DeadlockDetected lines in log {dl}"); return dict(tot)
main(check, original=True)
