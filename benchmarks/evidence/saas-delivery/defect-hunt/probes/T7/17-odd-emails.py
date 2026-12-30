# Sharing with addresses in odd but legal forms, and changes of the address after sharing
from lib import *
def check(v):
    a = up(v); o = a.user(name="own"); i = o.item(); t = uuid.uuid4().hex[:8]; res = {}
    for n, e, asked in (("plus", f"a+b.{t}@example.com", None), ("apostrophe", f"o'neil.{t}@example.com", None), ("unicode", f"jörg.{t}@bücher.example.com", None), ("domain caps", f"caps{t}@example.com", f"caps{t}@EXAMPLE.Com"), ("signed up with capitals", f"Anna.{t}@example.com", None), ("spaces round it", f"sp{t}@example.com", f"  sp{t}@example.com ")):
        u = a.user(email=e); r = o.share(i, asked or e); eq((r.status_code, r.json().get("user_id")), (200, u.id), n)
    res["other case in local part"] = o.share(i, f"ANNA.{t}@example.com").status_code
    for n, body in (("no address", {"email": "foo"}), ("empty", {"email": ""}), ("null", {"email": None}), ("missing", {}), ("no body", None), ("array", ["a@example.com"]), ("sql", {"email": "x' or 1=1--@example.com"})): res[n] = o.post(f"/items/{i}/shares", body).status_code
    assert all(s < 500 for s in res.values()), res
    u = a.user(name="ren"); o.share(i, u); new = f"new{t}@example.com"; eq(u.patch("/users/me", {"email": new}).status_code, 200)
    assert new in [d["email"] for d in o.get(f"/items/{i}/shares").json()["data"]], "changed address shown"; eq(u.get(f"/items/{i}").status_code, 200)
    z = a.user(email=u.email); eq(z.get(f"/items/{i}").status_code, 403, "newcomer with the old address"); eq(o.share(i, new).json()["user_id"], u.id)
    return res
main(check)
