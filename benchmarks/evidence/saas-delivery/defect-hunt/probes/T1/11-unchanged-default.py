"""Regression: a request without new parameters, the other endpoints' answers, and OpenAPI outside this endpoint equal original."""
from common import *
import json
def shot(a):
    o, h = a.user(); out = []
    insert(a.V, o, [(f"t{i}", None if i % 2 else f"d{i}", f"timestamptz '2026-01-01' + interval '{i*7919 % 150} minutes'") for i in range(150)])
    for q in ("", "?skip=10", "?limit=5", "?skip=149&limit=100", "?skip=150"):
        r = a.c.get(a.url + "/items/" + q, headers=h); j = r.json()
        out.append((r.status_code, r.headers["content-type"], list(j), j["count"], [(sorted(i), i["title"], i["description"], i["created_at"]) for i in j["data"]]))
    i = a.add(h, "One", "d"); u = a.url + "/items/" + i["id"]; _, h2 = a.user()
    for r in (a.c.get(u, headers=h), a.c.put(u, headers=h, json={"title": "Two"}), a.c.get(u, headers=h2), a.c.delete(u, headers=h2), a.c.delete(u, headers=h), a.c.get(u, headers=h),
              a.c.post(a.url + "/items/", headers=h, json={"title": ""}), a.c.post(a.url + "/items/", headers=h, json={"title": "x" * 256}), a.c.get(a.url + "/users/", headers=h), a.c.get(a.url + "/users/?skip=0&limit=1", headers=a.admin), a.c.get(a.url + "/items", headers=h)):
        j = r.json() if r.content else None
        out.append((r.status_code, sorted(j) if isinstance(j, dict) else j, j.get("title") if j else None, j.get("detail") if j and r.status_code < 422 else None))
    d = a.c.get(a.url + "/openapi.json").json(); g = d["paths"]["/api/v1/items/"].pop("get"); g.pop("parameters"); g.pop("description")
    return json.dumps([out, d, g], sort_keys=True, default=str)
ref = shot(Api("original"))
def check(V, a): return (s := shot(a)) == ref, "equal to original" if s == ref else "differs from original"
run(check)
