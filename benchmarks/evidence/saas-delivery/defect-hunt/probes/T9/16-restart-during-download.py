# deployment while a client downloads (2 workers): the client can tell that the file is cut or gets all of it; the new server works
from _lib import *
def f(a):
    uid, h = a.user(); a.seed(uid, 40000, title="repeat('t',250)", desc="repeat('d',250)")
    k = a.raw(h); b = k.recv(2048); time.sleep(1.5); t = time.time(); ctl("start", a.v, "2"); t = time.time() - t; end = "regular"
    try:
        while not b.endswith(b"\r\n0\r\n\r\n"):
            x = k.recv(1 << 16)
            if not x: end = "closed"; break
            b += x
    except OSError as e: end = type(e).__name__
    n = b.count(b"t,ddd"); m = len(rows(a.export(h).text)) - 1
    return (end != "regular" or n >= 39900) and m == 40000, f"download: {end} after {n} rows, restart took {t:.0f}s, afterwards {m} rows"
run(f, workers=2)
