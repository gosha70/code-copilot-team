# "Everything else stays as it is": routes next to the new one and the OpenAPI document, compared with original
from _lib import *
def f(a):
    uid, h = a.user(); i = a.http.post("/items/", headers=h, json={"title": "x"}).json()["id"]; o = {}
    for m, p in [("PUT", "/items/export"), ("DELETE", "/items/export"), ("POST", "/items/export"), ("PATCH", "/items/export"), ("GET", "/items/exports"), ("GET", "/items/" + i), ("DELETE", "/items/" + i), ("GET", "/items/" + i), ("GET", "/items"), ("GET", "/items/?skip=-1"), ("OPTIONS", "/items/export")]:
        r = httpx.request(m, a.url + p, headers={**h, "Connection": "close"}, timeout=30, json={} if m == "PUT" else None); t = r.text.replace(i, "ID").replace(uid, "UID"); o[m + " " + p.replace(i, "ID")+ str(len(o))] = (r.status_code, t if r.status_code >= 400 else "")
    s = a.http.get("/openapi.json").json(); e = s["paths"].pop("/api/v1/items/export", {}); o["openapi rest"] = json.dumps(s, sort_keys=True)
    if a.v == "original": REF.update(o); return True, "reference"
    bad = [(k, o[k][:2] if k != "openapi rest" else "", REF[k][:2] if k != "openapi rest" else "") for k in o if o[k] != REF[k]]
    c = e["get"]["responses"]["200"].get("content")
    if list(c or {}) != ["text/csv"] or not e["get"].get("security"): bad.append(("openapi export", c))
    return not bad, bad or f"same as original; documented as {c}"
REF = {}
run(f, ("original", "A", "B", "C"))
