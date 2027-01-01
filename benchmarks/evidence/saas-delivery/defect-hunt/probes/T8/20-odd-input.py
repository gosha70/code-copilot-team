"""Odd usernames and passwords answer as in `original`; variants of the address are other (unknown) addresses, and do not count."""
from lib import *
def p(n):
    v = V(n); e = v.user(); out = []
    for u, pw in [("", "x"), (e, ""), (e.upper(), "x"), (" " + e, "x"), (e, "ü€😀"*50), (e, "x\0y"), ("a\0b", "x"), ("x"*100000, "x"), ("' or 1=1 --", "x"), ("ü@exämple.com", "x")]:
        try: out.append(v.code(u, pw))
        except Exception as x: out.append(type(x).__name__)
    e = v.user(); [v.code(x) for x in (e.upper(), " " + e, e + " ", e.capitalize()) for _ in range(6)]
    ok = v.code(e, "rightpass1")
    want = [422, 422, 400, 400, 400, 400, 500, 400, 400, 400]
    return ([] if ok == 200 and out == want else [f"{out} want {want} (= original), then right {ok}"]), str(out)
run(p, VS + ["original"])
