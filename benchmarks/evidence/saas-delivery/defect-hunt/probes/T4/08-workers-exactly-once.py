"""R2: 4 worker processes, 300 parallel mixed changes, healthy receiver: every successful call gives exactly one event, equal to the answer."""
from lib import *
def f(v):
    rc = Receiver(); a = App(v, 4, on(rc.url)); exp = []
    def g(i):
        o = []; st, d, _ = a.call("POST", "/items/", {"title": f"i{i}"}); assert st == 200; o.append(("item.created", d))
        st, d, _ = a.call("PUT", f"/items/{d['id']}", {"description": str(i)}); assert st == 200; o.append(("item.updated", d))
        st, _, _ = a.call("DELETE", f"/items/{d['id']}"); assert st == 200; o.append(("item.deleted", d)); return o
    with ThreadPoolExecutor(12) as ex:
        for o in ex.map(g, range(100)): exp += o
    rs = rc.wait(300, 15, 2); key = lambda e, d: e + json.dumps(d, sort_keys=True)
    ok = sorted(key(*e) for e in exp) == sorted(key(r.json["event"], r.json["item"]) for r in rs) and all(r.sig_ok() for r in rs) and len({r.id for r in rs}) == 300
    return ok, f"{len(rs)} events for {len(exp)} calls"
run(f, parallel=False)
