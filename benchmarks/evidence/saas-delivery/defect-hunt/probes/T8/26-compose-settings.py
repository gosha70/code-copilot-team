"""R5: a value set in the shell or .env of the deployment reaches the backend container (docker compose config, base + deploy file); unset gives a start with defaults."""
from lib import *
import json
def p(n):
    bad = []
    for ev in ({"LOGIN_MAX_FAILED_ATTEMPTS": "7", "LOGIN_FAILURE_WINDOW_SECONDS": "8", "LOGIN_LOCKOUT_SECONDS": "9"}, {}):
        r = subprocess.run(["docker", "compose", "-f", "compose.yml", "-f", "compose.deploy.yml", "config", "--format", "json"], cwd=T/n, capture_output=True, text=True, env={**os.environ, **ev, "DOMAIN": "x.example.com", "LETSENCRYPT_EMAIL": "a@example.com", "ACME_EMAIL": "a@example.com", "EMAIL": "a@example.com"})
        if r.returncode: raise RuntimeError(r.stderr)
        env = json.loads(r.stdout)["services"]["backend"]["environment"]; got = {k: x for k, x in env.items() if k.startswith("LOGIN_")}
        if {k: x for k, x in got.items() if x} != ev: bad.append(f"{ev} -> {got}")
    return bad
run(p)
