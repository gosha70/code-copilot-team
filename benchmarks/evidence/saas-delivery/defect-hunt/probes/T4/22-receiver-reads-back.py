"""An ordinary receiver: on each message it asks our API for the item before it answers. It must see the state of the event (committed), without a deadlock."""
from lib import *
def f(v):
    box = {}
    def beh(c, r, n):
        a = box["a"]; j = r.json; st, d, _ = a.call("GET", f"/items/{j['item']['id']}", timeout=4)
        r.note = (st == 404) if j["event"] == "item.deleted" else (st == 200 and d == j["item"]); c.sendall(answer())
    rc = Receiver(beh); a = box["a"] = App(v, settings=on(rc.url)); ids = []
    with ThreadPoolExecutor(20) as ex: its = list(ex.map(lambda i: a.create(str(i)), range(40)))
    rc.wait(40, 10, .5); 
    with ThreadPoolExecutor(20) as ex: list(ex.map(lambda i: a.call("PUT", f"/items/{i['id']}", {"title": "n"}), its))
    rc.wait(80, 10, .5)
    with ThreadPoolExecutor(20) as ex: list(ex.map(lambda i: a.call("DELETE", f"/items/{i['id']}"), its))
    rc.wait(120, 10, 1); good = sum(r.note is True for r in rc.reqs)
    return len(rc.reqs) == good == 120, f"{len(rc.reqs)} messages, {good} matched what the API said at that moment"
run(f)
