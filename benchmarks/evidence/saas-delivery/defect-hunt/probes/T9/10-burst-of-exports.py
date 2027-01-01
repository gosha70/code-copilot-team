# concurrency: N exports at the same moment, ROUNDS times: all 200 and complete; a list request of another user one second later is answered.
# original: the same burst on the list.  WORKERS, N, ROUNDS, ITEMS, SPREAD (seconds over which the clients arrive) from the environment
from _lib import *
import threading, random
N = int(os.environ.get("N", 70)); ROUNDS = int(os.environ.get("ROUNDS", 1)); ITEMS = int(os.environ.get("ITEMS", 2500)); SPREAD = float(os.environ.get("SPREAD", 0))
def burst(a, h, path, n):
    res = []; go = threading.Barrier(n)
    def one(i):
        with httpx.Client(timeout=90) as c:
            go.wait(); time.sleep(SPREAD * i / n); t = time.time()
            try: r = c.get(a.url + path, headers=h); res.append((r.status_code, r.text.count("\n"), time.time() - t))
            except Exception as e: res.append((type(e).__name__, 0, time.time() - t))
    ts = [threading.Thread(target=one, args=(i,)) for i in range(n)]; [t.start() for t in ts]
    time.sleep(1); t0 = time.time(); r = a.http.get("/items/", headers=a.admin, params={"limit": 1}); other = (r.status_code, time.time() - t0)
    [t.join() for t in ts]; return res, other
def f(a):
    uid, h = a.user(); a.seed(uid, ITEMS); notes = []; ok = True; o = a.v == "original"
    for rep in range(ROUNDS):
        res, other = burst(a, h, "/items/?limit=100" if o else "/items/export", N)
        good = sum(1 for r in res if r[0] == 200 and (o or r[1] == ITEMS + 1)); ok &= good == N and other[0] == 200
        cut = sum(1 for r in res if r[0] == "RemoteProtocolError"); e5 = sum(1 for r in res if r[0] == 500)
        notes.append(f"{good}/{N} good, {e5} x 500, {cut} cut off, {max(r[2] for r in res):.1f}s, other request {other[0]} {other[1]:.1f}s")
        if other[0] != 200 or good < N: time.sleep(1)
    return ok, f"N={N}: " + "; ".join(notes)
run(f, ("A", "B", "C", "original"), workers=int(os.environ.get("WORKERS", 1)))
