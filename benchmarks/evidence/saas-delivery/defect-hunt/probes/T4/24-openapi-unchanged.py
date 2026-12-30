"""'The web pages stay as they are': the API description, from which their client is generated, equals the original's; also the answers' shape."""
from lib import *
def f(v):
    a = App(v); d = a.call("GET", "/openapi.json")[1]; o = App("original") if v == "A" else None
    if o: (ROOT / "run/original-openapi.json").write_text(json.dumps(o.call("GET", "/openapi.json")[1]))
    return d == json.loads((ROOT / "run/original-openapi.json").read_text()) and "paths" in d, f"{len(d['paths'])} paths"
run(f, parallel=False)
ctl("stop", "original")
