"""Items created, profile changed and logins good and bad of one account at the same time: no 5xx, no deadlock, nothing lost."""
from lib import *
def p(n):
    v = V(n, 2, LOGIN_MAX_FAILED_ATTEMPTS=1000); e = v.user(); h = v.token(e); bad = []
    t = time.monotonic()
    def items(): return [v.c.post("/items/", headers=h, json={"title": f"i{k}"}).status_code for k in range(20)]
    def prof(): return [v.c.patch("/users/me", headers=h, json={"full_name": f"n{k}"}).status_code for k in range(20)]
    def lo(pw): return [v.code(e, pw) for k in range(6)]
    r = burst([items]*3 + [prof]*2 + [lambda: lo("rightpass1")]*3 + [lambda: lo("bad")]*3); d = time.monotonic() - t
    cs = [c for x in r[:8] for c in x]; w = [c for x in r[8:] for c in x]
    if set(cs) != {200} or set(w) != {400}: bad.append(f"{set(cs)} {set(w)}")
    if v.c.get("/items/", headers=h).json()["count"] != 60: bad.append("items lost")
    if v.c.get("/users/me", headers=h).json()["full_name"] != "n19": bad.append("name lost")
    return bad, f"{d:.1f}s"
run(p, VS)
