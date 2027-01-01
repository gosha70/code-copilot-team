"""A login with the OLD password overlaps a password change (deterministic: the change's UPDATE is open while the login arrives, and is committed 1 s later).
Expected: afterwards the new password is in force. argon2 = ordinary account, bcrypt = account whose hash is upgraded at login."""
from lib import *
import threading, bcrypt
from pwdlib.hashers.argon2 import Argon2Hasher
def p(n):
    v = V(n); bad = []; info = []; new = Argon2Hasher().hash("brandnew11")
    for kind in ("argon2", "bcrypt"):
        e = v.user()
        if kind == "bcrypt": v.db('update "user" set hashed_password=%s where email=%s', (bcrypt.hashpw(b"rightpass1", bcrypt.gensalt(6)).decode(), e))
        with psycopg.connect(v.dsn) as c:
            c.execute('update "user" set hashed_password=%s where email=%s', (new, e)); out = []
            t = threading.Thread(target=lambda: out.append(v.code(e, "rightpass1"))); t.start(); time.sleep(1); c.commit(); t.join()
        a, b = v.code(e, "brandnew11"), v.code(e, "rightpass1"); info.append(f"{kind}: overlapping login {out[0]}, then new pw {a}, old pw {b}")
        if (a, b) != (200, 400): bad.append(f"{kind}: password change undone")
    return bad, str(info)
run(p, VS + ["original"])
