"""Two backend 'machines'. One freezes (SIGSTOP: paused VM, lost network) at 10 evenly spaced moments (0..90 ms) of a login of an account. Can the account log in through the other one,
and do the other one's other requests still work, while 20 more logins of the account are tried?"""
from lib import *
import signal, threading
def p(n):
    v = V(n); port = int(v.url.split(":")[2].split("/")[0]) + 500
    q = subprocess.Popen(["bash", "-c", f'eval "$({CTL} env {n})"; SMTP_HOST= exec fastapi run --host 127.0.0.1 --port {port} app/main.py'], cwd=T, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    u2 = f"http://127.0.0.1:{port}/api/v1"; bad = []; hung = 0; other = 0
    try:
        for _ in range(80):
            try: httpx.get(u2 + "/utils/health-check/"); break
            except httpx.HTTPError: time.sleep(.5)
        for k in range(10):
            e = v.user(); v.code(e, "rightpass1"); x = v.user(); v.login(x, "rightpass1", url=u2)
            t = threading.Thread(target=lambda: v.login(e, "rightpass1", url=u2)); t.start(); time.sleep(.01*k); os.killpg(q.pid, signal.SIGSTOP)
            def lo():
                try: return httpx.post(v.url + "/login/access-token", data={"username": e, "password": "rightpass1"}, timeout=4.5).status_code
                except httpx.TimeoutException: return "hung"
            def oth():
                time.sleep(2)
                try: return httpx.post(v.url + "/login/access-token", data={"username": x, "password": "rightpass1"}, timeout=2.4).status_code
                except httpx.TimeoutException: return "hung"
            r = burst([lo]*20 + [oth]); os.killpg(q.pid, signal.SIGCONT); t.join()
            hung += r[0] == "hung" and r[:20].count("hung") == 20; other += r[20] == "hung"; time.sleep(.5)
    finally: os.killpg(q.pid, signal.SIGKILL)
    if hung: bad.append(f"in {hung} of 10 freezes the account could not log in anywhere; in {other} of 10 the other accounts neither")
    return bad, f"[{hung} of 10]"
run(p, VS + ["original"])
