"""Events are independent: does a receiver's Set-Cookie change later requests? A receiver behind a gateway that sets a cookie with a new
name on each answer (nonce/correlation cookies) and refuses headers over 8 KB, as nginx and others do by default."""
from lib import *
def f(v):
    big = []
    def beh(c, r, n):
        size = sum(len(a) + len(b) + 4 for a, b in r.headers); big.append(size)
        c.sendall(answer(400) if size > 8192 else answer(200, extra=f"Set-Cookie: nonce.{time.time_ns()}={'n'*60}; Path=/; HttpOnly\r\n".encode()))
    rc = Receiver(beh); a = App(v, settings=on(rc.url)); 
    for i in range(130): a.create(str(i))
    time.sleep(1); lost = sum("status 400" in l for l in a.log().splitlines()); ck = sum(r.h("cookie") is not None for r in rc.reqs)
    return lost == 0, f"{ck} of {len(rc.reqs)} requests carry the receiver's cookies; header bytes first {big[0]}, last {big[-1]}; events refused for header size: {lost}"
run(f)
