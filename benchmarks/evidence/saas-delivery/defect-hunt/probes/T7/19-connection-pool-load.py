# 600 reads from 12, then 60 parallel clients on one worker: any 5xx / hang (pool of 15 connections)? Compared with original
from lib import *
import collections, time
def check(v):
    a = start(v); o, x = a.user(name="own"), a.user(name="x"); i = o.item(); res = {}
    if v != "original": o.share(i, x)
    else: x = o
    def job(k):
        try: return x.get(("/items/", f"/items/{i}", "/users/me")[k % 3], timeout=20).status_code
        except httpx.TimeoutException: return "timeout"
    for par in (12, 60):
        c = collections.Counter(); t = time.time()
        with ThreadPoolExecutor(par) as ex: c.update(ex.map(job, range(300)))
        res[par] = f"{dict(c)} {time.time()-t:.1f}s"
        if set(c) != {200}: start(v); raise AssertionError(res)
    return res
main(check, original=True)
