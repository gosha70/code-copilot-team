"""R2: simultaneous PUTs and DELETEs of one item: as many events as successful calls; each update event equals an answer the API gave."""
from lib import *
def f(v):
    rc = Receiver(); a = App(v, 2, on(rc.url)); bad = []; codes = {}
    for rnd in range(12):
        it = a.create("s"); i = it["id"]
        def g(k): return ("put", *a.call("PUT", f"/items/{i}", {"title": f"t{k}"})[:2]) if k < 8 else ("del", *a.call("DELETE", f"/items/{i}")[:2])
        with ThreadPoolExecutor(12) as ex: res = list(ex.map(g, range(12)))
        time.sleep(.6); ev = [r.json for r in rc.of(i)]
        for k, name in (("put", "item.updated"), ("del", "item.deleted")):
            ok = sum(r[0] == k and r[1] == 200 for r in res); n = sum(e["event"] == name for e in ev)
            if ok != n: bad.append(f"round {rnd}: {ok} {k} ok, {n} events")
        ans = sorted(json.dumps(r[2], sort_keys=True) for r in res if r[0] == "put" and r[1] == 200)
        if ans != sorted(json.dumps(e["item"], sort_keys=True) for e in ev if e["event"] == "item.updated"): bad.append("item differs from answer")
        for r in res: codes[(r[0], r[1])] = codes.get((r[0], r[1]), 0) + 1
    return not bad, f"codes {codes}; {bad}"
run(f)
