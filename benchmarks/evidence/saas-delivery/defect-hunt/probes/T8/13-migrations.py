"""Migration on a database with users, items; old code on the new schema (rolling deployment); down and up again; model == schema; api unchanged."""
from lib import *
def py(n, code):
    r = subprocess.run(["bash", "-c", f'eval "$({CTL} env {n})"; {code}'], cwd=T, capture_output=True, text=True); return r.returncode, (r.stdout + r.stderr)[-400:]
def p(n):
    bad = []; ctl("reset", n)
    db = ctl("db", n)
    # schema of `original` first, with data
    ctl("start", n); ctl("stop", n)
    rc, o = py(n, "alembic downgrade fe56fa70289e")
    if rc: bad.append("downgrade " + o)
    def ins(e):
        with psycopg.connect(db, autocommit=True) as c: c.execute('insert into "user"(id,email,is_active,is_superuser,hashed_password,created_at) values (gen_random_uuid(),%s,true,false,%s,now())', (e, h))
    import bcrypt; h = bcrypt.hashpw(b"rightpass1", bcrypt.gensalt(4)).decode()
    ins("old@example.com"); v = V(n)
    if v.code("old@example.com") != 400 or v.code("old@example.com", "rightpass1") != 200: bad.append("old row")
    ins("rolling@example.com")          # what the old code inserts while the new schema is there
    if v.code("rolling@example.com") != 400 or v.code("rolling@example.com", "rightpass1") != 200: bad.append("row of old code")
    for _ in range(5): v.code("old@example.com")
    rc, o = py(n, "alembic check"); 
    if rc: bad.append("alembic check: " + o)
    v.stop(); rc, o = py(n, "alembic downgrade -1"); 
    if rc: bad.append("downgrade with data " + o)
    v.start(); 
    if v.code("old@example.com", "rightpass1") != 200: bad.append("after down/up")
    v.stop(); ctl("reset", n); return bad
run(p)
