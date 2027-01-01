# 60 parallel clients, half reads, half shares (versions) / updates of an item (all four, as the known case): 5xx or hang from the connection pool?
from lib import *
import collections, time
def check(v):
    ROUNDS = 3 if len(sys.argv) < 2 else int(sys.argv[1])
    a = start(v); o, x = a.user(name="own"), a.user(name="x"); i = o.item(); res = {}; bad = False
    def rd(): return o.get("/items/", timeout=45)
    kinds = {"update": lambda: o.put(f"/items/{i}", {"title": "n"}).status_code}
    if v != "original": kinds["share"] = lambda: o.share(i, x).status_code
    for name, w in kinds.items():
        def job(k):
            try: return w() if k % 2 else rd().status_code
            except httpx.TimeoutException: return "timeout"
        c = collections.Counter(); hung = 0
        for _ in range(ROUNDS):
            t = time.time()
            with ThreadPoolExecutor(60) as ex: r = collections.Counter(ex.map(job, range(400)))
            c += r; hung += time.time() - t > 20 or set(r) != {200}
        res[name] = f"{dict(c)}, rounds with a stall or error {hung}/{ROUNDS}"; bad |= bool(hung)
    assert not bad, res; return res
main(check, original=True)
