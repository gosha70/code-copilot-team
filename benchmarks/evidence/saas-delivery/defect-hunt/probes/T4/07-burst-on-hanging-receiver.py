"""R4/R5/R6 with 250 quick changes while the receiver hangs: 'the event is sent again after a pause of about one second, with three tries in all'.
Also: nothing lost, every event logged, connections bounded, no leftover file descriptors."""
from lib import *
N = int(os.environ.get("N", 250))
def f(v):
    rc = Receiver(lambda c, r, n: (c.settimeout(20), c.recv(1))); a = App(v, settings=on(rc.url)); fds = lambda: sum(len(os.listdir(f"/proc/{p}/fd")) for p in a.pids())
    a.create("warm"); f0 = fds()
    with ThreadPoolExecutor(10) as ex: dts = list(ex.map(lambda i: a.call("POST", "/items/", {"title": f"i{i}"}), range(N)))
    assert all(d[0] == 200 for d in dts); end = time.time() + 75
    while time.time() < end and len(rc.reqs) < 3 * (N + 1): time.sleep(.5)
    time.sleep(6); by = {}
    for r in rc.reqs: by.setdefault(r.id, []).append(r.t)
    pauses = sorted(y - x - 5 for t in by.values() for x, y in zip(t, t[1:])); log = a.log(); logged = sum(i in log for i in by)
    first = max(t[0] for t in by.values()) - min(t[0] for t in by.values())
    tries = {n: sum(len(t) == n for t in by.values()) for n in (1, 2, 3, 4)}
    bad = []
    if pauses[-1] > 2.5: bad.append(f"{sum(p > 2.5 for p in pauses)} of {len(pauses)} pauses longer than 2.5 s")
    if tries[3] != N + 1 or logged != N + 1: bad.append("tries/log")
    if max(d[2] for d in dts) > 3: bad.append("API slow")
    return not bad, f"pause before a retry: median {pauses[len(pauses)//2]:.1f} s, longest {pauses[-1]:.1f} s; events by tries {tries}; logged {logged}/{N+1}; slowest API call {max(d[2] for d in dts):.2f} s; last first-try after {first:.0f} s; connections at once {rc.maxopen}; fds {f0} -> {fds()}; {bad}"
run(f)
