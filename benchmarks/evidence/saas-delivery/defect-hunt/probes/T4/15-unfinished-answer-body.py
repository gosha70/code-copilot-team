"""R4: the status decides, whatever happens to the body of the answer: a 200/404 whose body never ends is one try; after a 500 whose body
never ends the next try comes about one second later. Also: does the receiver see its answer cut off when it sends the body 0.3 s later?"""
from lib import *
def beh(c, r, n):
    k = r.json["item"]["title"]; r.t_ans = time.time()
    if k == "late body":
        c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 200000\r\n\r\n"); time.sleep(.3)
        try:
            for _ in range(20): c.sendall(b"x" * 10000); time.sleep(.01)
            r.note = "complete"
        except OSError as e: r.note = type(e).__name__
    else:
        c.sendall(f"HTTP/1.1 {k} X\r\nContent-Type: text/plain\r\n\r\nstart".encode()); c.settimeout(9)
        try: c.recv(1)
        except OSError: pass
def f(v):
    rc = Receiver(beh); a = App(v, settings=on(rc.url)); ids = {k: a.create(k)["id"] for k in ("200", "404", "500", "late body")}; time.sleep(19)
    t = {k: [round(r.t - rc.of(i)[0].t, 1) for r in rc.of(i)] for k, i in ids.items()}; note = rc.of(ids["late body"])[0].note
    lg = {k: a.log().count(rc.of(i)[0].id) for k, i in ids.items()}
    p = [y - x for x, y in zip(t["500"], t["500"][1:])]
    ok = [len(t[k]) for k in ("200", "404", "500")] == [1, 1, 3] and all(x < 2 for x in p) and list(lg.values()) == [0, 1, 1, 0]
    return ok, f"tries at {t}; receiver's own view of a late body: {note}; log lines {lg}"
run(f)
