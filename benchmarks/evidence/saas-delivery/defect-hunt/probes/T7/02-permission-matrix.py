# R4: every operation x every kind of caller, incl. missing item and no login
from lib import *
def check(v):
    a = up(v); o, r_, s, t = a.user(name="own"), a.user(name="reader"), a.user(name="stranger"), a.user(name="third"); n = 0
    def ops(i, target): return [("GET", f"/items/{i}", None), ("PUT", f"/items/{i}", {"title": "hacked"}), ("DELETE", f"/items/{i}", None), ("POST", f"/items/{i}/shares", {"email": t.email}), ("POST", f"/items/{i}/shares", {"email": "nobody@example.com"}), ("POST", f"/items/{i}/shares", {"email": o.email}), ("GET", f"/items/{i}/shares", None), ("DELETE", f"/items/{i}/shares/{target}", None), ("DELETE", f"/items/{i}/shares/{uuid.uuid4()}", None)]
    i = o.item("orig"); eq(o.share(i, r_).status_code, 200)
    for who, name in [(r_, "reader"), (s, "stranger"), (a.anon, "anon")]:
        for m, p, j in ops(i, r_.id):
            want = 401 if who is a.anon else 200 if (name == "reader" and m == "GET" and p == f"/items/{i}") else 403
            eq(who.r(m, p, json=j).status_code, want, f"{name} {m} {p} {j}"); n += 1
    for who, name in [(o, "owner"), (a.admin, "admin"), (r_, "reader"), (a.anon, "anon")]:
        for m, p, j in ops(uuid.uuid4(), r_.id):
            eq(who.r(m, p, json=j).status_code, 401 if name == "anon" else 404, f"{name} missing item {m} {p}"); n += 1
    eq(o.get(f"/items/{i}").json()["title"], "orig"); eq([d["user_id"] for d in o.get(f"/items/{i}/shares").json()["data"]], [r_.id])
    # bad token, inactive reader
    bad = U(a, "x", token="abc"); eq(bad.get(f"/items/{i}/shares").status_code, 403, "bad token as elsewhere")
    a.admin.patch(f"/users/{r_.id}", {"is_active": False}); eq(r_.get(f"/items/{i}").status_code, 400, "inactive reader as elsewhere")
    return f"{n} combinations"
main(check)
