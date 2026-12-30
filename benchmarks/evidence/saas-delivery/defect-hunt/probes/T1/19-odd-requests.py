"""Repeated parameters, plus as blank, long junk, HEAD/redirect with query, search text that looks like other parameters."""
from common import *
def check(V, a):
    _, h = a.user(); a.add(h, "one two", "c&d=e"); a.add(h, "one+two"); a.add(h, "zzz"); bad = []
    for q, n in (("search=one+two", 1), ("search=one%2Btwo", 1), ("search=c%26d%3De", 1), ("search=one&search=zzz", 1), ("search=zzz&search=", 3), ("Search=zzz", 3), ("search[]=zzz", 3), ("search=zzz&junk=" + "j" * 20000, 1), ("search=limit%3D0", 0)):
        r = a.c.get(a.url + "/items/?" + q, headers=h)
        if r.status_code != 200 or r.json()["count"] != n: bad.append((q[:40], r.status_code, r.text[:60]))
    r = httpx.get(a.url + "/items?search=zzz&sort_by=title", headers=h, trust_env=False, follow_redirects=True)
    if r.json().get("count") != 1: bad.append("redirect loses query")
    if a.c.get(a.url + "/items/?search=" + "s" * 40000, headers=h).status_code != 422: bad.append("40 kB search")
    return not bad, f"wrong: {bad}"
run(check)
