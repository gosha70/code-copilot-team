# Same requests as today, answers compared with original after removing shared_with_me (status + body shape)
from lib import *
def run(v):
    a = up(v); u, w = a.user(), a.user(); out = []; i = u.item("one"); ids = {i: "I", u.id: "U", w.id: "W"}
    def rec(who, m, p, **k):
        try: r = who.r(m, p, **k); b = r.text
        except Exception as e: out.append(type(e).__name__); return
        try:
            j = r.json(); j.pop("shared_with_me", 0) if isinstance(j, dict) else 0
            for d in (j.get("data") or []) if isinstance(j, dict) else []: d.pop("shared_with_me", 0)
            b = repr(j)
        except ValueError: pass
        for x, y in ids.items(): b = b.replace(x, y)
        import re; b = re.sub(r"20\d\d-[^'\"]*Z", "TS", b); b = b.replace(u.email, "ue").replace(w.email, "we"); out.append((m, p.replace(i, "I"), r.status_code, b))
    for who in (u, w, a.anon):
        for q in ("", "?limit=-1", "?skip=-1", "?limit=abc", "?limit=9223372036854775808", "?limit=2147483648", "?skip=5"): rec(who, "GET", "/items/" + q)
        rec(who, "GET", f"/items/{i}"); rec(who, "GET", "/items/not-a-uuid"); rec(who, "PUT", f"/items/{i}", json={}); rec(who, "PUT", f"/items/{i}", json={"title": ""}); rec(who, "PUT", f"/items/{i}", json={"title": None}); rec(who, "PUT", f"/items/{i}", json={"title": "T2", "description": "d", "owner_id": w.id})
        rec(who, "POST", "/items/", json={"title": "x" * 256}); rec(who, "POST", "/items/", json={"title": "nul\u0000"}); rec(who, "PUT", f"/items/{i}", json={"description": None})
    rec(u, "GET", "/items"); rec(w, "DELETE", f"/items/{i}"); rec(u, "DELETE", f"/items/{i}"); rec(u, "DELETE", f"/items/{i}")
    return out
O = None
def check(v):
    global O; O = O or run("original"); g = run(v); eq(len(g), len(O)); diff = [(x, y) for x, y in zip(g, O) if x != y]; eq(diff[:2], [], f"{len(diff)} answers differ (version, original)"); return f"{len(g)} answers equal"
main(check)
