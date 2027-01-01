"""R2/R3: fields, values equal to the API's answer, signature over the bytes, for admin and normal user; odd text; no event for refused calls,
user deletion and off-limits calls."""
from lib import *
def f(v):
    rc = Receiver(); a = App(v, settings=on(rc.url)); bad = []
    u, tok = a.user(); _, tok2 = a.user()
    title = "ü 😀 \u2028 \"q\" \\ </script> \x01\x7f" ; exp = []
    for t in (a.token, tok):
        st, it, _ = a.call("POST", "/items/", {"title": title, "description": "日" * 255}, t); assert st == 200, it; exp.append(("item.created", it))
        st, i2, _ = a.call("PUT", f"/items/{it['id']}", {"description": None}, t); assert st == 200; exp.append(("item.updated", i2))
        st, i3, _ = a.call("PUT", f"/items/{it['id']}", {}, t); assert st == 200; exp.append(("item.updated", i3))
        st, i4, _ = a.call("PUT", f"/items/{it['id']}", {"title": "x" * 255}, a.token); assert st == 200; exp.append(("item.updated", i4))
        st, _, _ = a.call("DELETE", f"/items/{it['id']}", None, a.token); assert st == 200; exp.append(("item.deleted", i4))
    n = len(exp)
    st, it, _ = a.call("POST", "/items/", {"title": "mine"}, tok); exp.append(("item.created", it)); iid = it["id"]
    refused = [a.call("PUT", f"/items/{iid}", {"title": "z"}, tok2)[0], a.call("DELETE", f"/items/{iid}", None, tok2)[0], a.call("PUT", f"/items/{iid}", {"title": ""}, tok)[0],
      a.call("POST", "/items/", {"title": "x" * 256}, tok)[0], a.call("DELETE", "/items/00000000-0000-4000-8000-000000000000", None, tok)[0], a.call("POST", "/items/", {"title": "q"}, "bad")[0],
      a.call("PUT", f"/items/{iid}", {"title": None}, tok)[0], a.call("POST", "/items/", {"title": "nul\0"}, tok)[0]]
    assert a.call("DELETE", f"/users/{u['id']}")[0] == 200
    rs = rc.wait(len(exp), 10, 1.5)
    got = [(r.json["event"], r.json["item"]) for r in rs]
    for e in exp:
        if e not in got: bad.append(f"missing/other: {e[0]}")
    if len(got) != len(exp): bad.append(f"{len(got)} events, expected {len(exp)}")
    for r in rs:
        if set(r.json) != {"id", "event", "occurred_at", "item"}: bad.append(str(r.json.keys()))
        if not r.sig_ok(): bad.append("signature")
        if r.h("content-type") != "application/json" or not r.line.startswith("POST /hook "): bad.append(str((r.line, r.h("content-type"))))
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)", r.json["occurred_at"]): bad.append(r.json["occurred_at"])
        if not isinstance(r.id, str): bad.append("id type")
    if len({r.id for r in rs}) != len(rs): bad.append("ids repeat")
    return not bad, f"{len(rs)} events, refused calls {refused}; {bad}"
run(f)
