"""R1: compose.yml hands both settings to the backend container; default .env has them; also with special characters, also together with compose.deploy.yml."""
from lib import *
def f(v):
    out = {}
    for name, files in {"compose.yml": ["compose.yml"], "with deploy": ["compose.yml", "compose.deploy.yml"]}.items():
        for env in ({}, on("https://h.example/x?a=1&b=%20", "a#b$c 'd' é")):
            cmd = ["docker", "compose"] + sum([["-f", x] for x in files], []) + ["config", "--format", "json"]
            r = subprocess.run(cmd, cwd=ROOT / v, env={**ENV, "DOMAIN": "x.y", "EMAIL": "a@b.c", "STACK_NAME": "s", **env}, capture_output=True, text=True); assert r.returncode == 0, r.stderr
            e = json.loads(r.stdout)["services"]["backend"]["environment"]; got = {k: e.get(k) for k in ("WEBHOOK_URL", "WEBHOOK_SECRET")}
            want = env or {"WEBHOOK_URL": "", "WEBHOOK_SECRET": ""}; got = {k: (x or "").replace("$$", "$") for k, x in got.items()} if None not in got.values() else got
            out[name, bool(env)] = got == want or got
    d = (ROOT / v / ".env").read_text(); inenv = "WEBHOOK_URL=" in d and "WEBHOOK_SECRET=" in d
    return inenv and all(x is True for x in out.values()), f".env lists both: {inenv}; {out}"
run(f, stop=False)
