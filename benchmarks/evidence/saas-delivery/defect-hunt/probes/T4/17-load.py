"""R5 under load: 40 clients for 3 s of create+update+delete, receiver healthy / hanging / refusing; `original` as the yardstick."""
from lib import *
def load(a, secs=3, n=40):
    end = time.time() + secs; lat = []; err = []
    def g(_):
        while time.time() < end:
            try:
                st, d, dt = a.call("POST", "/items/", {"title": "l"}); lat.append(dt); st == 200 or err.append(st)
                for m, b in (("PUT", {"title": "m"}), ("DELETE", None)):
                    st, _, dt = a.call(m, f"/items/{d['id']}", b); lat.append(dt); st == 200 or err.append(st)
            except Exception as e: err.append(type(e).__name__)
    with ThreadPoolExecutor(n) as ex: list(ex.map(g, range(n)))
    lat.sort(); return f"{len(lat)/secs:.0f}/s p95 {lat[int(len(lat)*.95)]:.2f} max {lat[-1]:.2f} err {len(err)}", lat[-1] < 3 and not err, len(lat)
def rss(a): return sum(int(re.search(r"VmRSS:\s+(\d+)", open(f"/proc/{p}/status").read())[1]) for p in a.pids()) // 1024
def f(v):
    if v == "original": a = App(v); r = load(a); return r[1], f"no webhook: {r[0]}, rss {rss(a)} MB"
    out = []; ok = True; got = []
    rc = Receiver(lambda c, r, n: c.sendall(answer())); a = App(v, settings=on(rc.url)); r = load(a); t = time.time(); rs = rc.wait(r[2], 20, .5)
    ok &= r[1] and len({q.id for q in rs}) == r[2] == len(rs); out.append(f"healthy: {r[0]}, events {len(rs)}/{r[2]}, last {max(q.t for q in rs)-t:.1f} s after the load")
    rc = Receiver(lambda c, r, n: time.sleep(20)); a = App(v, settings=on(rc.url)); r = load(a); ok &= r[1]; out.append(f"hanging: {r[0]}, rss {rss(a)} MB")
    a = App(v, settings=on("http://127.0.0.1:1/")); r = load(a); ok &= r[1]; out.append(f"refusing: {r[0]}, rss {rss(a)} MB")
    return ok, "; ".join(out)
run(f, original=True, parallel=False)
