"""Rows from before the created_at column (NULL there): update and delete them."""
from lib import *
def f(v):
    rc = Receiver(); a = App(v, settings={} if v == "original" else on(rc.url)); out = {}
    own = a.call("GET", "/users/me")[1]["id"]
    def row(t, c):
        import uuid; i = str(uuid.uuid4()); a.psql(f"insert into item(id, title, owner_id, created_at) values ('{i}', '{t}', '{own}', {c})"); return i
    i = row("old", "null"); out["null created_at"] = (a.call("PUT", f"/items/{i}", {"title": "n"})[0], a.call("DELETE", f"/items/{i}")[0])
    time.sleep(.7); ev = [(r.json["event"], r.json["item"]["created_at"]) for r in rc.reqs]
    ok = out["null created_at"] == (200, 200) and (v == "original" or sorted(ev) == [("item.deleted", None), ("item.updated", None)])
    return ok, f"{out}; events {ev}"
run(f, original=True)
