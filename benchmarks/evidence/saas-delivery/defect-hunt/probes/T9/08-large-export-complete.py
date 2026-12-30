# R4, R6: 300000 items: all there, in order, no duplicate; memory of the server stays flat; time; health check answers meanwhile
from _lib import *
import threading
def f(a):
    uid, h = a.user(); N = 300000; a.seed(uid, N, title="repeat('t',100)||i", desc="repeat('d',150)||i")
    m0 = a.rss(); peak = [m0]; lat = []; stop = threading.Event()
    def watch():
        with httpx.Client() as c:
            while not stop.is_set():
                t = time.time(); c.get(a.url + "/utils/health-check/", timeout=60); lat.append(time.time() - t); peak[0] = max(peak[0], a.rss()); time.sleep(.1)
    w = threading.Thread(target=watch); w.start(); t = time.time(); r = a.export(h); t = time.time() - t; stop.set(); w.join()
    R = rows(r.text)[1:]; ids = {x[0] for x in R}; ok = len(R) == len(ids) == N and all(x[1].endswith("t" + str(i)) for i, x in enumerate(R, 1))
    return ok and peak[0] - m0 < 80 and max(lat) < 3, f"{len(R)} rows, complete+ordered={ok}, {len(r.content)/1e6:.0f} MB in {t:.1f}s, server memory +{peak[0]-m0:.0f} MB, health max {max(lat):.2f}s"
run(f)
