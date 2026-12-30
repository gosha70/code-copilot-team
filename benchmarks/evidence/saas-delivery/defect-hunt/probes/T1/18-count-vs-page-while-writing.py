"""An item appears and disappears 300 times while its owner lists: do count and rows of one answer (all on one page) agree?"""
from common import *
import threading
def check(V, a):
    o, h = a.user(); [a.add(h, f"k{i}") for i in range(3)]; stop = threading.Event()
    def w():
        with httpx.Client(timeout=30, trust_env=False) as c:
            while not stop.is_set():
                i = c.post(a.url + "/items/", headers=h, json={"title": "k-temp"}).json()["id"]; c.delete(a.url + f"/items/{i}", headers=h)
    t = threading.Thread(target=w); t.start(); d = 0
    try:
        for _ in range(500):
            g = a.get(h) if V == "original" else a.get(h, search="K")
            d += g["count"] != len(g["data"])
    finally: stop.set(); t.join()
    return d == 0, f"{d} of 500 answers with count != rows"
run(check, ("A", "B", "C", "original"))
