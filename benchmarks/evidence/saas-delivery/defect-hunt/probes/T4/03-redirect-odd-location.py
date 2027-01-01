"""R4: a 3xx answer allows no further try, whatever its Location says."""
from lib import *
LOC = {"valid": b"https://example.com/x", "relative": b"/login", "bad-port": b"http://host:port/x", "scheme-relative-path": b"https:login", "open-bracket": b"http://[bad/", "tab": b"/a\tb", "empty": b"", "utf8": "/ü".encode(), "mailto": b"mailto:a@b.c"}
def f(v):
    rc = Receiver(lambda c, r, n: c.sendall(answer(302, extra=b"Location: " + LOC[r.json["item"]["title"]] + b"\r\n"))); a = App(v, settings=on(rc.url))
    ids = {k: a.create(k)["id"] for k in LOC}; time.sleep(4); n = {k: len(rc.of(i)) for k, i in ids.items()}
    return all(x == 1 for x in n.values()), f"tries per Location (expected 1 each): {n}; log e.g.: {[l for l in a.log().splitlines() if 'given up' in l or 'giving up' in l][-1:]}"
run(f)
