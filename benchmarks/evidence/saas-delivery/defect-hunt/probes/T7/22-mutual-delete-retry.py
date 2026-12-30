# Consequence of probe 11 with just ONE item shared each way: does the loser of the deadlock lose data, and does a second try work?
from lib import *
import threading
def check(v):
    a = start(v, 2); lost = 0; N = 15
    for _ in range(N):
        p, q = a.user(name="p"), a.user(name="q"); pi, qi = p.item(), q.item()
        if v != "original": p.share(pi, q); q.share(qi, p)
        b = threading.Barrier(2)
        def rm(u): b.wait(); return a.admin.delete(f"/users/{u.id}").status_code
        with ThreadPoolExecutor(2) as ex: r = list(ex.map(rm, (p, q)))
        for u, i, s in ((p, pi, r[0]), (q, qi, r[1])):
            if s != 200: lost += 1; eq(u.get(f"/items/{i}").status_code, 200, "still complete"); eq(a.admin.delete(f"/users/{u.id}").status_code, 200, "second try")
    start(v); assert not lost, f"{lost} of {N} pairs: one deletion answered 500, that user and items unchanged, second try 200"
main(check, original=True)
