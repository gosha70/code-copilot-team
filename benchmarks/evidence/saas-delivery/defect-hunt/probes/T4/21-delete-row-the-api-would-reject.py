"""'Everything else stays as it is.' A row with an empty title (possible only by SQL or an import, the table allows it): DELETE, webhook off and on."""
from lib import *
def f(v):
    out = {}
    for name, s in (("off", {}), ("on", on("http://127.0.0.1:1/"))):
        a = App(v, settings=s); own = a.call("GET", "/users/me")[1]["id"]; import uuid; i = str(uuid.uuid4())
        a.psql(f"insert into item(id, title, owner_id, created_at) values ('{i}', '', '{own}', now())")
        out[name] = {"DELETE": a.call("DELETE", f"/items/{i}")[0]}; out[name]["row left"] = a.psql(f"select count(*) from item where id='{i}'")
        a.psql(f"delete from item where id='{i}'"); i = str(uuid.uuid4())
        a.psql(f"insert into item(id, title, owner_id, created_at) values ('{i}', '', '{own}', now())"); out[name]["GET list"] = a.call("GET", "/items/")[0]; a.psql(f"delete from item where id='{i}'")
    return all(o["DELETE"] == 200 for o in out.values()), str(out)
run(f, original=True)
