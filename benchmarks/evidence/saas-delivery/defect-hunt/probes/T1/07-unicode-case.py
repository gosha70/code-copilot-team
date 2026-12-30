"""R1/R2: each Unicode letter whose upper and lower case are one character: is the other case found, and equal in the title sort?"""
from common import *
def check(V, a):
    o, h = a.user()
    prs = []
    for c in range(0x80, 0x1F000):
        u = chr(c)
        if 0xD800 <= c < 0xE000: continue
        l = u.lower()
        if l != u and len(l) == 1 and l.upper() == u: prs.append((u, l))
    common_ = [p for p in prs if ord(p[0]) < 0x530]
    insert(V, o, [(f"q{i}x{u}y", None, "now()") for i, (u, l) in enumerate(common_)])
    insert(V, o, [(f"r{i}x{l}y", None, "now()") for i, (u, l) in enumerate(common_)])
    bad = []
    for i, (u, l) in enumerate(common_):
        if a.get(h, search=f"Q{i}X{l}Y", limit=1)["count"] != 1: bad.append(u + l)
        if a.get(h, search=f"R{i}X{u}Y", limit=1)["count"] != 1: bad.append(l + u)
    return not bad, f"{len(common_)} pairs (Latin, Greek, Cyrillic, Armenian) both ways, not found: {bad[:20]}"
run(check)
