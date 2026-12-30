# D2 outage: 60 clients that stall in the middle of a download; the other endpoints must still answer (pool is 15) and the stalled downloads finish
from _lib import *
def f(a):
    uid, h = a.user(); a.seed(uid, 20000, title="repeat('t',250)", desc="repeat('d',250)")
    ks = []
    for _ in range(60): ks.append(a.raw(h))
    st = [k.recv(2048)[9:12] for k in ks]; bad = sum(x != b"200" for x in st)
    if bad: return False, f"{bad} of 60 downloads were refused with {set(st) - {b'200'}}"
    for _ in range(40):    # let the first pages be read: 60 requests compete for the processor
        time.sleep(.5); held = a.conns("state<>'idle'")
        if not held: break
    time.sleep(2); held = a.conns("state<>'idle'"); T = []
    for _ in range(10):
        t = time.time(); r = a.http.get("/items/", headers=h, params={"limit": 1}); T.append(time.time() - t); assert r.status_code == 200
    m = a.rss(); k = ks[0]; b = b""; k.settimeout(20)
    while not b.endswith(b"\r\n0\r\n\r\n"):
        x = k.recv(1 << 16)
        if not x: break
        b += x
    fin = b.endswith(b"0\r\n\r\n"); [k.close() for k in ks]
    return held == 0 and max(T) < 3 and fin, f"busy connections {held}, slowest other request {max(T):.2f}s, server {m:.0f} MB, stalled download finished={fin}"
run(f)
