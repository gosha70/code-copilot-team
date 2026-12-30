# R3: shared_with_me in POST, PUT, GET, list; owner, reader, admin, admin with a share; demoted admin
from lib import *
def check(v):
    a = up(v); o, x = a.user(name="own"), a.user(name="x"); ad2 = a.user(name="adm"); a.admin.patch(f"/users/{ad2.id}", {"is_superuser": True})
    c = o.post("/items/", {"title": "a"}).json(); i = c["id"]; eq(c["shared_with_me"], False, "create")
    o.share(i, x); o.share(i, ad2)
    f = lambda u: (u.get(f"/items/{i}").json()["shared_with_me"], [d["shared_with_me"] for d in u.list(limit=1000)["data"] if d["id"] == i])
    eq(f(o), (False, [False]), "owner"); eq(f(x), (True, [True]), "reader"); eq(f(a.admin), (False, [False]), "admin"); eq(f(ad2), (True, [True]), "admin with share")
    eq(o.put(f"/items/{i}", {"title": "b"}).json()["shared_with_me"], False, "owner put"); eq(a.admin.put(f"/items/{i}", {"title": "b"}).json()["shared_with_me"], False, "admin put"); eq(ad2.put(f"/items/{i}", {"title": "b"}).json()["shared_with_me"], True, "admin with share put")
    a.admin.patch(f"/users/{ad2.id}", {"is_superuser": False}); eq(f(ad2), (True, [True]), "demoted admin"); eq(ad2.put(f"/items/{i}", {"title": "c"}).status_code, 403)
    o.unshare(i, ad2); eq(ad2.get(f"/items/{i}").status_code, 403, "demoted admin after unshare")
main(check)
