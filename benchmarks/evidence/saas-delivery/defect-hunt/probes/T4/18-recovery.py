"""The receiver hangs for a while (150 changes) and then works again: every event that had a try left arrives, and new events get through."""
from lib import *
def f(v):
    bad_until = [1e18]
    def beh(c, r, n):
        if r.t < bad_until[0]: time.sleep(6)
        else: c.sendall(answer()); r.note = "ok"
    rc = Receiver(beh); a = App(v, settings=on(rc.url))
    with ThreadPoolExecutor(10) as ex: list(ex.map(lambda i: a.create(str(i)), range(150)))
    time.sleep(3); bad_until[0] = time.time(); t = time.time(); new = a.create("new")["id"]
    while time.time() - t < 25 and not any(r.note for r in rc.of(new)): time.sleep(.05)
    dt = time.time() - t; time.sleep(4); ok = {r.id for r in rc.reqs if r.note}; allids = {r.id for r in rc.reqs}
    return len(ok) == len(allids) == 151, f"{len(ok)} of 151 delivered; a new event arrived {dt:.1f} s after the receiver recovered"
run(f)
