"""An old bcrypt hash is still upgraded at a good login, not at a refused one; the wrong password on such an account counts."""
from lib import *
import bcrypt
def p(n):
    v = V(n, LOGIN_LOCKOUT_SECONDS=2); bad = []; e = v.user(); q = lambda: v.db('select hashed_password from "user" where email=%s', (e,))[0][0]
    v.db('update "user" set hashed_password=%s where email=%s', (bcrypt.hashpw(b"rightpass1", bcrypt.gensalt(6)).decode(), e))
    c = [v.code(e) for _ in range(5)] + [v.code(e, "rightpass1")]
    if c != [400]*5+[429] or not q().startswith("$2b$"): bad.append(f"{c} {q()[:8]}")
    time.sleep(2.2); c = v.code(e, "rightpass1")
    if c != 200 or not q().startswith("$argon2id$"): bad.append(f"upgrade {c} {q()[:8]}")
    if v.code(e, "rightpass1") != 200: bad.append("login after upgrade")
    return bad
run(p)
