# migrations: up from original with data, no difference between models and database, down and up again, data intact, one head
from _lib import *
import hashlib
def f(a):
    uid, h = a.user(); a.seed(uid, 5000); before = hashlib.md5(a.export(h).content).hexdigest(); ctl("stop", a.v)
    def al(*x): 
        r = subprocess.run(["bash", "-c", f'eval "$({CTL} env {a.v})"; alembic ' + " ".join(x)], capture_output=True, text=True); return r.returncode, (r.stdout + r.stderr).strip().splitlines()
    out = [("check", *al("check")), ("heads", *al("heads")), ("down", *al("downgrade", "fe56fa70289e"))]
    with a.db() as c: idx1 = c.execute("select count(*) from pg_indexes where tablename='item'").fetchone()[0]; n1 = c.execute("select count(*) from item where owner_id=%s", (uid,)).fetchone()[0]
    out.append(("up", *al("upgrade", "head")))
    ctl("start", a.v); after = hashlib.md5(a.export(h).content).hexdigest()
    bad = [(o[0], o[2][-1:]) for o in out if o[1]]
    if len(out[1][2]) != 1: bad.append(("heads", out[1][2]))
    return not bad and idx1 == 1 and n1 == 5000 and before == after, bad or f"{[l for l in out[0][2] if 'No new' in l]}; indexes after down {idx1}, items {n1}, export identical"
run(f)
