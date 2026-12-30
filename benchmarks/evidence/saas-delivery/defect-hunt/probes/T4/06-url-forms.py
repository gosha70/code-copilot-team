"""R1/R2: the message reaches WEBHOOK_URL as written. The version's real send_item_event, run directly, with many spellings of the address."""
from lib import *
CODE = '''
import os, sys, time, uuid
try:
    from app.webhooks import send_item_event
    from app.models import ItemPublic
except Exception as e:
    print("START-ERROR", type(e).__name__); sys.exit()
send_item_event("item.created", ItemPublic(id=uuid.uuid4(), owner_id=uuid.uuid4(), title="x")); time.sleep(2.6)
'''
def f(v):
    rc = Receiver(); p = rc.port; out = {}; bad = []
    b = f"http://127.0.0.1:{p}"; import base64
    basic = "Basic " + base64.b64encode(b"us er:p@s:s/%").decode()
    C = {"query token": (b + "/h?token=a%2Fb+c%20d&x=", "/h?token=a%2Fb+c%20d&x=", None), "no path": (b, "/", None), "no path, query": (b + "?t=1", "/?t=1", None),
      "encoded path": (b + "/a%2Fb%20c/", "/a%2Fb%20c/", None), "unicode path": (b + "/ü", "/%C3%BC", None), "space in path": (b + "/a b", "/a%20b", None),
      "user info": (f"http://us%20er:p%40s:s%2F%25@127.0.0.1:{p}/h", "/h", basic), "upper case scheme": (f"HTTP://127.0.0.1:{p}/h", "/h", None), "localhost": (f"http://localhost:{p}/h", "/h", None),
      "fragment": (b + "/h#f", "/h", None), "double slash": (b + "//h", "//h", None), "special characters": (b + "/h;a=b:c@d/$x,(y)'!*", "/h;a=b:c@d/$x,(y)'!*", None), "query with ?/|": (b + "/h?u=http://x/?y=1&t=[a]", None, None),
      "trailing newline": (b + "/h\n", "/h", None), "trailing space": (b + "/h ", "/h", None), "leading space": (" " + b + "/h", "/h", None), "one slash": (f"http:/127.0.0.1:{p}/h", None, None)}
    for k, (url, path, auth) in C.items():
        n = len(rc.reqs)
        sh = f"eval \"$('{CTL}' env {v})\"; exec python -c \"$CODE\""
        r = subprocess.run(["bash", "-c", sh], cwd=ROOT, env={**ENV, "CODE": CODE, **on(url)}, capture_output=True, text=True)
        got = rc.reqs[n:]
        if "START-ERROR" in r.stdout: out[k] = "refuses to start"
        elif not got: out[k] = "NOTHING ARRIVES (" + " ".join(re.findall(r"(?:InvalidURL|UnsupportedProtocol|ConnectError)", r.stderr)[-1:]) + ")"
        else:
            q = got[0]; out[k] = q.path + (" +auth" if q.h("authorization") else "")
            if path and q.path != path or q.h("authorization") != auth: out[k] = f"WRONG {q.path} {q.h('authorization')}"
        if out[k].startswith(("NOTHING", "WRONG")): bad.append(k)
    return not bad, f"bad: { {k: out[k] for k in bad} }  | all: {out}"
run(f)
