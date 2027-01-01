# odd but legal clients: keep-alive reuse, HEAD, Range, If-None-Match, Accept: application/json, CORS from the frontend, token in the wrong place
from _lib import *
def f(a):
    uid, h = a.user(); a.seed(uid, 3000); full = a.export(h).content; bad = []
    for hh in ({"Range": "bytes=0-9"}, {"Accept": "application/json"}, {"Accept-Encoding": "gzip"}, {"If-None-Match": "*"}, {"Origin": "http://localhost:5173"}):
        for _ in range(2):
            r = a.http.get("/items/export", headers={**h, **hh})
            if r.status_code != 200 or r.content != full: bad.append((hh, r.status_code))
    if r.headers.get("access-control-allow-origin") != "http://localhost:5173": bad.append("CORS")
    q = a.http.get("/items/export", params={"token": h["Authorization"][7:]})
    if q.status_code != 401: bad.append(q.status_code)
    s1 = a.http.head("/items/export", headers=h).status_code; s2 = a.http.head("/items/", headers=h).status_code
    if s1 != s2: bad.append(("HEAD", s1, s2))
    return not bad, bad or f"all bodies identical; HEAD {s1} like the list; expose-headers {r.headers.get('access-control-expose-headers')}"
run(f)
