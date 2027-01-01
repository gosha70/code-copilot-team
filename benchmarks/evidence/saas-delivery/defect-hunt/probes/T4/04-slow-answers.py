"""R4/R5: 5-second limit for the whole answer; hanging, trickling, never accepting and refusing receivers; API answer time."""
from lib import *
def beh(c, r, n):
    k = r.json["item"]["title"]
    if k == "4.4s": time.sleep(4.4); c.sendall(answer())
    if k == "5.7s": time.sleep(5.7); c.sendall(answer())
    if k == "hang": time.sleep(30)
    if k == "trickle":
        for b in b"HTTP/1.1 200 OK\r\nX-Pad: " + b"a" * 100: c.sendall(bytes([b])); time.sleep(.3)
    if k == "second-ok": time.sleep(30) if n == 1 else c.sendall(answer())
def f(v):
    rc = Receiver(beh); a = App(v, settings=on(rc.url)); bad = []; EXP = {"4.4s": 1, "5.7s": 3, "hang": 3, "trickle": 3, "second-ok": 2}; ts = []
    ids = {}
    for k in EXP:
        st, d, dt = a.call("POST", "/items/", {"title": k}); assert st == 200; ts.append(round(dt, 2)); ids[k] = d["id"]
    time.sleep(20); log = a.log(); out = {}
    for k, n in EXP.items():
        rs = rc.of(ids[k]); gaps = [round(y.t - x.t, 1) for x, y in zip(rs, rs[1:])]; lg = log.count(rs[0].id); out[k] = (len(rs), gaps)
        if len(rs) != n or lg != (n == 3) or any(not 5.7 <= g <= 7 for g in gaps): bad.append((k, len(rs), gaps, lg))
    # a port that nobody accepts on: the kernel completes no more than the backlog
    s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(0); fill = []
    for _ in range(3):
        q = socket.socket(); q.setblocking(False); q.connect_ex(s.getsockname()); fill.append(q)
    a = App(v, settings=on(f"http://127.0.0.1:{s.getsockname()[1]}/x")); st, d, dt = a.call("POST", "/items/", {"title": "x"}); ts.append(round(dt, 2)); time.sleep(18.5)
    nl = [l for l in a.log().splitlines() if "given up" in l or "giving up" in l]
    if len(nl) != 1: bad.append(("no-accept log", nl))
    r = App(v, settings=on("http://127.0.0.1:1/x")); st, d, dt = r.call("POST", "/items/", {"title": "x"}); ts.append(round(dt, 2)); time.sleep(3.5)
    nl2 = [l for l in r.log().splitlines() if "given up" in l or "giving up" in l]
    if len(nl2) != 1: bad.append(("refused log", nl2))
    if max(ts) > 3: bad.append("API slow")
    return not bad, f"tries,gaps {out}; API seconds {ts}; no-accept: {nl}; refused: {nl2}; {bad}"
run(f)
