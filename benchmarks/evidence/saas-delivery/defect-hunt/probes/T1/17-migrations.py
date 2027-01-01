"""No version needs a schema change: alembic downgrade -1 / upgrade head with data keeps items and the list still answers."""
from common import *
def check(V, a):
    o, h = a.user(); a.add(h, "Survivor"); 
    def al(*x): return subprocess.run(["bash", "-c", f'eval "$({CTL} env {V})"; alembic ' + " ".join(x)], capture_output=True, text=True)
    r = [al("downgrade", "-1"), al("upgrade", "head"), al("check")]
    g = a.get(h, search="surv", sort_by="title")
    return not any(x.returncode for x in r[:2]) and g["count"] == 1, f"alembic {[x.returncode for x in r]} (down, up, check), found {g['count']}; heads {al('heads').stdout.strip()}"
run(check, ("A", "B", "C", "original"))
