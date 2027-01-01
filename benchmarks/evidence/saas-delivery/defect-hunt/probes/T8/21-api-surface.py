"""The new state does not show in, and cannot be set through, the API; the OpenAPI document of `original` is unchanged."""
from lib import *
def spec(n):
    r = subprocess.run(["bash", "-c", f'eval "$({CTL} env {n})"; python -W ignore -c "import json,app.main as m; print(json.dumps(m.app.openapi(),sort_keys=True))"'], cwd=T, capture_output=True, text=True); return r.stdout.splitlines()[-1]
def p(n):
    v = V(n); bad = []; e = v.user(); uid = v.last_id; h = v.token(e); adm = v.admin()
    if spec(n) != spec("original"): bad.append("OpenAPI differs")
    keys = set(v.c.get("/users/me", headers=h).json())
    if keys != {"email", "is_active", "is_superuser", "full_name", "id", "created_at"}: bad.append(f"keys {keys}")
    for _ in range(5): v.code(e)
    junk = {"locked_until": None, "failed_logins": [], "failed_login_at": [], "full_name": "q"}
    v.c.patch("/users/me", headers=h, json=junk); r = v.c.patch(f"/users/{uid}", headers=adm, json=junk)
    if set(r.json()) != keys or v.code(e, "rightpass1") != 429: bad.append("lock can be changed")
    e2 = f"z{uuid.uuid4().hex[:8]}@example.com"; v.c.post("/users/signup", json={"email": e2, "password": "rightpass1", "locked_until": "2099-01-01T00:00:00Z"})
    if v.code(e2, "rightpass1") != 200: bad.append("signup sets lock")
    if any("lock" in k or "failed" in k for u in v.c.get("/users/", headers=adm).json()["data"] for k in u): bad.append("listed")
    return bad
run(p)
