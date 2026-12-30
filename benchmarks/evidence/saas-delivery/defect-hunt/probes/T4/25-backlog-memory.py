"""Resource use: 10,000 events handed over while the receiver hangs (the version's real send_item_event run directly): memory and speed of the hand-over."""
from lib import *
CODE = '''
import time, uuid, re
from app.webhooks import send_item_event
from app.models import ItemPublic
rss = lambda: int(re.search(r"VmRSS:\\s+(\\d+)", open("/proc/self/status").read())[1]) // 1024
mk = lambda i: ItemPublic(id=uuid.uuid4(), owner_id=uuid.uuid4(), title="t" * 50, description="d" * 200)
send_item_event("item.created", mk(0)); time.sleep(1); r0 = rss(); t = time.time(); worst = 0
for i in range(10000):
    x = time.time(); send_item_event("item.created", mk(i)); worst = max(worst, time.time() - x)
dt = time.time() - t; time.sleep(4); print("OUT", r0, rss(), round(dt, 1), round(worst, 3))
'''
def f(v):
    rc = Receiver(lambda c, r, n: time.sleep(30))
    r = subprocess.run(["bash", "-c", f"eval \"$('{CTL}' env {v})\"; exec python -c \"$CODE\""], cwd=ROOT, env={**ENV, "CODE": CODE, **on(rc.url)}, capture_output=True, text=True)
    a, b, dt, w = [l for l in r.stdout.splitlines() if l.startswith("OUT")][0].split()[1:]
    return int(b) - int(a) < 150 and float(w) < 1, f"memory {a} -> {b} MB, i.e. {(int(b)-int(a))/10:.0f} KB per waiting event; hand-over of all {dt} s, slowest {w} s; connections at once {rc.maxopen}"
run(f)
