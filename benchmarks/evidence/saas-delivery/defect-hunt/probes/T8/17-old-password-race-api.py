"""16 in a natural way, only through the API: 30 tries of a login with the old password (bcrypt hash) while the logged-in user changes the password."""
from lib import *
import bcrypt, random
def p(n):
    v = V(n, 2); undone = 0; N = 30; codes = []; h = bcrypt.hashpw(b"rightpass1", bcrypt.gensalt(12)).decode()
    for k in range(N):
        e = v.user(); tok = v.token(e); v.db('update "user" set hashed_password=%s where email=%s', (h, e)); d = random.random()*.5 - .1
        def ch(): time.sleep(max(0, -d)); return v.c.patch("/users/me/password", headers=tok, json={"current_password": "rightpass1", "new_password": "brandnew11"}).status_code
        def lo(): time.sleep(max(0, d)); return v.code(e, "rightpass1")
        c, l = burst([ch, lo]); codes.append((c, l))
        if c == 200 and v.code(e, "brandnew11") != 200: undone += 1
    return ([f"{undone} of {N} confirmed password changes undone"] if undone else []), str({c: codes.count(c) for c in set(codes)})
run(p, VS + ["original"])
