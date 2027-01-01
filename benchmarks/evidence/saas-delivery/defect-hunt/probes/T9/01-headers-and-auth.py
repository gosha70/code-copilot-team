# R1, R5: status, headers, no BOM, empty user, 401 without login, inactive/bad/expired token as the other endpoints
from _lib import *
def f(a):
    uid, h = a.user(); r = a.export(h); bad = []
    if r.status_code != 200: bad.append(r.status_code)
    if r.headers["content-type"].replace(" ", "").lower() != "text/csv;charset=utf-8": bad.append(r.headers["content-type"])
    d = r.headers["content-disposition"]
    if not d.startswith("attachment") or "items.csv" not in d: bad.append(d)
    if r.content.rstrip(b"\r\n") != b"id,title,description,created_at": bad.append(r.content[:80])
    n = a.http.get("/items/export"); 
    if n.status_code != 401: bad.append(("no login", n.status_code))
    for name, hh in {"garbage": {"Authorization": "Bearer x"}, "basic": {"Authorization": "Basic eDp5"}, "empty": {"Authorization": "Bearer"}}.items():
        x, y = a.http.get("/items/export", headers=hh), a.http.get("/items/", headers=hh)
        if (x.status_code, x.text) != (y.status_code, y.text): bad.append((name, x.status_code, y.status_code))
    a.http.patch(f"/users/{uid}", headers=a.admin, json={"is_active": False})
    x, y = a.export(h), a.http.get("/items/", headers=h)
    if (x.status_code, x.text) != (y.status_code, y.text) or x.status_code != 400: bad.append(("inactive", x.status_code))
    a.http.delete(f"/users/{uid}", headers=a.admin); x = a.export(h)
    if x.status_code != 404: bad.append(("deleted", x.status_code))
    return not bad, bad or f"{r.headers['content-type']} | {d}"
run(f)
