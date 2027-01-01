"""R4/R6: number of tries, pause of about 1 s, same body, log line, for 29 kinds of answers."""
from lib import *
def reset(c): c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, __import__("struct").pack("ii", 1, 0))
CASES = {**{f"s{s}": (1, answer(s), s < 300) for s in (200, 201, 202, 204, 226, 299, 300, 304, 400, 401, 403, 404, 408, 409, 410, 413, 422, 429, 499)},
  **{f"s{s}": (3, answer(s), False) for s in (500, 501, 502, 503, 504, 599)},
  "early-hints-then-200": (1, b"HTTP/1.1 103 Early Hints\r\nLink: </x>\r\n\r\n" + answer(200), True),
  "http1.0-no-length": (1, b"HTTP/1.0 200 OK\r\n\r\nhi", True),
  "no-reason-phrase": (1, b"HTTP/1.1 200\r\nContent-Length: 0\r\n\r\n", True),
  "201-with-location": (1, answer(201, extra=b"Location: http://[bad\r\n"), True),
  "307-same-host": (1, answer(307, extra=b"Location: /other\r\n"), False),
  "200-bad-gzip+cookie": (1, answer(200, b"plain", extra=b"Content-Encoding: gzip\r\nSet-Cookie: =;;=\xff; expires=never\r\n"), True),
  "200-truncated-body": (1, b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nabc", True),
  "close": (3, b"", False), "reset": (3, None, False), "garbage": (3, b"hello\r\n\r\n", False), "half-head": (3, b"HTTP/1.1 200 OK\r\nX-", False)}
def beh(c, r, n):
    d = CASES[r.json["item"]["title"]][1]
    reset(c) if d is None else c.sendall(d)
    if d and len(d) > 0: c.shutdown(socket.SHUT_WR); c.settimeout(2); c.recv(1)
def f(v):
    rc = Receiver(beh); a = App(v, settings=on(rc.url)); bad = []
    ids = {k: a.create(k)["id"] for k in CASES}; time.sleep(6); log = a.log()
    for k, (n, _, ok) in CASES.items():
        rs = rc.of(ids[k]); 
        if len(rs) != n: bad.append(f"{k}: {len(rs)} tries, expected {n}")
        if len({r.body for r in rs}) > 1: bad.append(f"{k}: body differs")
        p = [round(b.t - a_.t, 2) for a_, b in zip(rs, rs[1:])]
        if any(not .8 <= x <= 1.7 for x in p): bad.append(f"{k}: pauses {p}")
        lines = [l for l in log.splitlines() if rs and rs[0].id in l]
        if len(lines) != (0 if ok else 1): bad.append(f"{k}: {len(lines)} log lines")
    return not bad, f"{len(CASES)} kinds of answers; {bad}"
if __name__ == "__main__": run(f)
