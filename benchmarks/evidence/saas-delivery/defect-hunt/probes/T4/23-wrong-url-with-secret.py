"""Both settings have a value but the address is wrong: what happens, and does the output show the secrets?"""
from lib import *
def f(v):
    out = {}; leak = False
    for u in ("example.com/hook", "ftp://h/x"):
        try: App(v, settings=on(u, "TOPSECRETVALUE")); out[u] = "starts"
        except Exception as e:
            m = (ROOT / "run" / f"{v}.migrate.log").read_text(); leak |= "TOPSECRET" in m; out[u] = "refuses to start: " + re.sub(r"\s+", " ", m[m.find("validation error"):])[:260]
    return not leak, str(out)
run(f)
