"""R2: 'A call that is refused or fails sends nothing.' Commit fails in the database; then connections are cut; then all works again."""
from lib import *
def f(v):
    rc = Receiver(); a = App(v, settings=on(rc.url)); it = a.create("x"); rc.wait(1)
    a.psql("""create or replace function boom() returns trigger language plpgsql as $$ begin raise exception 'boom'; end $$;
      create constraint trigger boom after insert or update or delete on item deferrable initially deferred for each row execute function boom();""")
    try:
        st = [a.call("POST", "/items/", {"title": "n"})[0], a.call("PUT", f"/items/{it['id']}", {"title": "n"})[0], a.call("DELETE", f"/items/{it['id']}")[0]]
    finally: a.psql("drop trigger boom on item; drop function boom()")
    time.sleep(1); n = len(rc.reqs)
    a.psql("select pg_terminate_backend(pid) from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid()")
    st2 = a.call("PUT", f"/items/{it['id']}", {"title": "after"})[0]; time.sleep(.7)
    ok = st == [500] * 3 and n == 1 and st2 == 200 and len(rc.reqs) == 2 and rc.reqs[-1].json["item"]["title"] == "after"
    return ok, f"failed calls {st}, events after them {n-1}; after cut connections PUT {st2}, events {len(rc.reqs)-n}"
run(f)
