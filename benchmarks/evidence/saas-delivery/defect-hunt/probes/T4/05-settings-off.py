"""R1: 'The webhook is on when both have a value. Otherwise nothing is sent, and the application starts and works as it does today.'"""
from lib import *
def f(v):
    rc = Receiver(); bad = {}
    for name, s in {"both empty": on("", ""), "url only": on(rc.url, ""), "secret only": on("", "x"), "url without scheme, no secret": on("example.com/hook", ""), "placeholder url, no secret": on("changethis", ""), "ftp url, no secret": on("ftp://h/x", ""), "blank url, no secret": on(" ", "")}.items():
        try:
            a = App(v, settings=s); i = a.create(); a.call("PUT", f"/items/{i['id']}", {"title": "b"}); assert a.call("DELETE", f"/items/{i['id']}")[0] == 200
        except Exception as e: bad[name] = "does not start: " + " ".join(re.findall(r"WEBHOOK_URL\s+.*", str(e))[:1])[:110]
    time.sleep(.5)
    if rc.reqs: bad["sent"] = len(rc.reqs)
    return not bad, str(bad)
run(f)
