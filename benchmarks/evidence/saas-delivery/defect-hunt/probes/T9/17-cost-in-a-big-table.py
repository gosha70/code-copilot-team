# large data: 1 500 000 items of others in the table; small and empty exports stay fast, late pages cost the same as early ones
from _lib import *
def f(a):
    o, _ = a.user(); u, h = a.user(); e, he = a.user(); b, hb = a.user()
    a.seed(o, 1500000, created="now() - i*interval '1 millisecond'"); a.seed(u, 50); a.seed(b, 100000)
    def t(hh, n): 
        s = time.time(); r = a.export(hh); assert len(rows(r.text)) - 1 == n; return time.time() - s
    x, y, z = min(t(h, 50) for _ in range(3)), min(t(he, 0) for _ in range(3)), t(hb, 100000)
    with a.db() as c: c.execute("delete from item where owner_id=%s", (o,))
    return x < .5 and y < .5 and z < 20, f"50 items {x*1000:.0f} ms, none {y*1000:.0f} ms, 100000 items {z:.1f} s"
run(f)
