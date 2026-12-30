# 60 clients that start within 3 s download 10000 items each at full speed; 10 other users keep listing: nobody gets an error or a cut file
from _lib import *
import threading
def f(a):
    uid, h = a.user(); a.seed(uid, 10000); _, h2 = a.user(); notes = []; ok = True
    for n in (60,):
        res = []; lst = []; stop = threading.Event()
        def exp(i):
            time.sleep(3 * i / n)
            try:
                with httpx.stream("GET", a.url + "/items/export", headers=h, timeout=100) as r: res.append((r.status_code, sum(x.count(b"\n") for x in r.iter_bytes())))
            except Exception as e: res.append((type(e).__name__, 0))
        def ls():
            while not stop.is_set():
                t = time.time()
                try: s = httpx.get(a.url + "/items/", headers=h2, timeout=100).status_code
                except Exception as e: s = type(e).__name__
                lst.append((s, time.time() - t)); time.sleep(.2)
        L = [threading.Thread(target=ls) for _ in range(10)]; E = [threading.Thread(target=exp, args=(i,)) for i in range(n)]
        t = time.time(); [x.start() for x in L + E]; [x.join() for x in E]; t = time.time() - t; stop.set(); [x.join() for x in L]
        g = sum(1 for r in res if r == (200, 10001)); b = [s for s, _ in lst if s != 200]; ok &= g == n and not b
        notes.append(f"{g}/{n} exports good in {t:.0f}s, lists {len(lst)-len(b)} good {len(b)} bad, slowest {max(x for _, x in lst):.1f}s")
        if not ok: break
    return ok, "; ".join(notes)
run(f)
