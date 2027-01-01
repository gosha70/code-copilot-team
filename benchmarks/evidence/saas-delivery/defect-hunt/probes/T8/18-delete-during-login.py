"""The account is deleted while it logs in: no 5xx."""
from lib import *
import random
def p(n):
    v = V(n, 2); seen = {}; adm = v.admin()
    for k in range(40):
        e = v.user(); uid = v.last_id
        def de(): time.sleep(random.random()*.25); return v.c.delete(f"/users/{uid}", headers=adm).status_code
        def lo(): time.sleep(random.random()*.1); return v.code(e, "rightpass1")
        for c in burst([de] + [lo]*4 + [lambda: v.code(e)]*2): seen[c] = seen.get(c, 0) + 1
    f = [f"{seen[c]} answers {c}" for c in seen if c >= 500]
    return f, str(seen)
run(p, VS + ["original"])
