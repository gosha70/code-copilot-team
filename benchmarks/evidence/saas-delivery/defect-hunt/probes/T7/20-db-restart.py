# Restart of the database under the running application: next requests are answered, shares are kept
from lib import *
import time
def check(v):
    a = start(v); o, x = a.user(name="own"), a.user(name="x"); i = o.item(); o.share(i, x)
    with ThreadPoolExecutor(5) as ex: list(ex.map(lambda _: x.list(), range(20)))
    subprocess.run(["docker", "restart", "-t", "3", "hunt-T7"], check=True, capture_output=True)
    for _ in range(60):
        if subprocess.run(["docker", "exec", "hunt-T7", "pg_isready", "-h", "127.0.0.1", "-q"]).returncode == 0: break
        time.sleep(.5)
    eq([x.get(f"/items/{i}").status_code for _ in range(20)], [200] * 20, "after restart"); eq(x.list()["count"], 1); eq(o.unshare(i, x).status_code, 200)
main(check)
