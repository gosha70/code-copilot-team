# "Everything else stays as it is": openapi of each version against original; only the promised changes
from lib import *
def spec(v): a = up(v); return a.c.get(a.base + "/openapi.json").json()
O = None
def check(v):
    global O; O = O or spec("original"); s = spec(v); d = []
    for p in O["paths"]:
        for m, op in O["paths"][p].items():
            n = dict(s["paths"].get(p, {}).get(m, {})); o = dict(op); n.pop("description", None); o.pop("description", None)
            if n != o: d.append(f"{m} {p}")
    new = sorted(f"{m.upper()} {p}" for p in s["paths"] for m in s["paths"][p] if m not in O["paths"].get(p, {}))
    eq(len(new), 3, f"new operations {new}"); eq(d, [], "changed operations")
    eq([k for k in O["components"]["schemas"] if s["components"]["schemas"].get(k) != O["components"]["schemas"][k]], ["ItemPublic"], "changed schemas")
    return str([k for k in s["components"]["schemas"] if k not in O["components"]["schemas"]])
main(check)
