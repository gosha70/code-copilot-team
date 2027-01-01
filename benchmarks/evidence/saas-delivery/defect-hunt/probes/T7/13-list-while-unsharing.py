# R3/R5 under concurrency: each item in x's list that belongs to somebody else must carry shared_with_me=true
from lib import *
import threading, time
def check(v):
    a = start(v, 2); o, x = a.user(name="own"), a.user(name="x"); its = [o.item() for _ in range(4)]; stop = threading.Event(); n = 0; wrong = 0; cnt = 0; other = 0
    def flip(i):
        while not stop.is_set(): o.share(i, x); o.unshare(i, x)
    def lst():
        nonlocal n, wrong, cnt, other
        while not stop.is_set():
            r = x.get("/items/")
            if r.status_code != 200: other += 1; continue
            j = r.json(); n += 1; wrong += any(not d["shared_with_me"] for d in j["data"]); cnt += j["count"] != len(j["data"])
    ts = [threading.Thread(target=flip, args=(i,)) for i in its] + [threading.Thread(target=lst) for _ in range(3)]
    [t.start() for t in ts]; time.sleep(8); stop.set(); [t.join() for t in ts]; start(v)
    msg = f"{n} lists: {wrong} with a foreign item marked shared_with_me=false, {cnt} with count != items, {other} not 200"
    assert not wrong and not other, msg; return msg
main(check)
