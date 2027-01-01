"""R4: limits and bad values, as raw query strings."""
from common import *
BAD = ["limit=0","limit=-1","limit=101","limit=abc","limit=","limit=1.5","limit=99999999999999999999999","skip=-1","skip=abc","skip=","skip=1.5","skip=-99999999999999999999999",
 "sort_by=","sort_by=id","sort_by=Title","sort_by=TITLE","sort_by=title%20","sort_by=owner_id","sort_by=description","sort_by=title,id","sort_order=","sort_order=ASC","sort_order=DESC","sort_order=ascending","sort_order=asc;","search="+"a"*101, "sort_by=title&sort_order=up","sort_by=created_at&limit=1000", "limit=NaN", "limit=inf","skip=true"]
OK = ["limit=1","limit=100","skip=0","skip=1000000","skip=2147483648","skip=9223372036854775807","skip=9223372036854775807&limit=100","skip=9223372036854775808","skip="+"9"*200,"sort_by=title","sort_by=created_at","sort_order=asc","sort_order=desc","sort_by=title&sort_order=asc&search=x&skip=0&limit=1","search=","unknown=1"]
def check(V, a):
    _, h = a.user(); [a.add(h, f"x{i}") for i in range(3)]; bad = []
    for q in BAD:
        s = a.c.get(a.url + "/items/?" + q, headers=h).status_code
        if s != 422: bad.append((q[:40], s))
    for q in OK:
        r = a.c.get(a.url + "/items/?" + q, headers=h)
        if r.status_code != 200 or r.json()["count"] != 3: bad.append((q[:40], r.status_code, r.text[:80]))
    r = a.c.get(a.url + "/items/?limit=0")
    if r.status_code != 401: bad.append(("no login", r.status_code))
    return not bad, f"{len(BAD)} bad, {len(OK)} good values, wrong: {bad}"
run(check)
