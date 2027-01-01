"""'a user who is logged in already is not affected'; lock belongs to the account also after change of address; delete+signup starts clean."""
from lib import *
def p(n):
    v = V(n); bad = []; e = v.user(); h = v.token(e)
    for _ in range(5): v.code(e)
    def ok(m, u, **k):
        r = v.c.request(m, u, headers=h, **k)
        if r.status_code != 200: bad.append(f"{m} {u} {r.status_code} {r.text[:80]}")
        return r
    ok("GET", "/users/me"); ok("POST", "/login/test-token"); i = ok("POST", "/items/", json={"title": "x"}).json(); ok("GET", "/items/"); ok("DELETE", f"/items/{i['id']}")
    ok("PATCH", "/users/me/password", json={"current_password": "rightpass1", "new_password": "otherpass1"})
    if v.code(e, "otherpass1") != 429: bad.append("password change ended the lock")
    e2 = "n" + e; ok("PATCH", "/users/me", json={"email": e2, "full_name": "Z"})
    if v.code(e2, "otherpass1") != 429: bad.append("change of address ended the lock")
    if v.code(e, "otherpass1") != 400: bad.append("old address not 400")
    ok("DELETE", "/users/me"); v.user(email=e2)
    if v.code(e2, "rightpass1") != 200: bad.append("new account inherits lock")
    return bad
run(p)
