"""R5: the settings work in real time; empty = default; invalid values are refused at the start."""
from lib import *
def p(n):
    bad = []; v = V(n, LOGIN_MAX_FAILED_ATTEMPTS=2, LOGIN_FAILURE_WINDOW_SECONDS=3, LOGIN_LOCKOUT_SECONDS=2)
    e = v.user(); a = v.code(e); time.sleep(3.3); b = v.code(e); c = v.code(e); r = v.login(e, "rightpass1")
    if [a, b, c, r.status_code] != [400, 400, 400, 429] or r.headers["retry-after"] not in "12": bad.append(f"2/3/2: {a,b,c,r.status_code}")
    time.sleep(2.2)
    if v.code(e, "rightpass1") != 200: bad.append("lock did not end")
    v.start(LOGIN_MAX_FAILED_ATTEMPTS=1, LOGIN_LOCKOUT_SECONDS=1); e = v.user(); got = [v.code(e), v.code(e)]; time.sleep(1.2); got += [v.code(e, "rightpass1")]
    if got != [400, 429, 200]: bad.append(f"max=1 {got}")
    v.start(LOGIN_MAX_FAILED_ATTEMPTS="", LOGIN_LOCKOUT_SECONDS="", LOGIN_FAILURE_WINDOW_SECONDS=""); e = v.user(); got = [v.code(e) for _ in range(6)]
    if got != [400]*5+[429]: bad.append(f"empty {got}")
    v.stop()
    for k in ("LOGIN_MAX_FAILED_ATTEMPTS", "LOGIN_FAILURE_WINDOW_SECONDS", "LOGIN_LOCKOUT_SECONDS"):
        for x in ("0", "-1", "1.5", "abc"):
            r = subprocess.run(["bash", "-c", f'eval "$({CTL} env {n})"; {k}={x} python -c "import app.core.config"'], cwd=T, capture_output=True, text=True)
            if r.returncode == 0: bad.append(f"{k}={x} accepted")
    return bad
run(p)
