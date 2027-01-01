# R2+R7: items from before the created_at column (NULL there), own and shared mixed: paging stable, readable; their place in the list is reported
from lib import *
def check(v):
    a = up(v); o, x = a.user(name="own"), a.user(name="x"); old = [o.item(f"old{k}") for k in range(5)]
    with db(v) as d: d.execute("update item set created_at=null where id=any(%s)", (old,))
    new = [o.item(f"new{k}") for k in range(3)]
    if v != "original": [o.share(i, x) for i in old + new]
    u = x if v != "original" else o; ids = [d["id"] for d in u.list()["data"]]; pages = [u.list(skip=s, limit=1)["data"][0]["id"] for s in range(8)]
    place = "undated items come " + ("after" if ids[:3] == new[::-1] else "before") + " the dated ones"
    assert u.get(f"/items/{old[0]}").status_code == 200
    assert sorted(pages) == sorted(old + new), f"paging one by one shows {len(set(pages))} of 8 items; {place}"
    return place
main(check, original=True)
