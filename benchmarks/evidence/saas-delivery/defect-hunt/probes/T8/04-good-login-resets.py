"""R4: a successful login resets the count; an inactive user's right password is recorded only as information."""
from lib import *
def p(n):
    v = V(n); bad = []; e = v.user()
    for k in range(3):
        got = [v.code(e) for _ in range(4)] + [v.code(e, "rightpass1")]
        if got != [400]*4+[200]: bad.append(f"round {k} {got}")
    got = [v.code(e) for _ in range(6)]
    if got != [400]*5+[429]: bad.append(f"then {got}")
    e = v.user(); v.db('update "user" set is_active=false where email=%s', (e,))
    r = v.login(e, "rightpass1")
    if (r.status_code, r.json()["detail"]) != (400, "Inactive user"): bad.append("inactive answer " + r.text)
    got = [v.code(e) for _ in range(4)] + [v.code(e, "rightpass1"), v.code(e), v.code(e)]
    return bad, f"(inactive user, 4 wrong, right, 2 wrong: {got})"
run(p)
