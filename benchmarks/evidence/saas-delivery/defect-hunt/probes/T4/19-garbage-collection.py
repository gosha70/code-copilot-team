"""The event loop holds tasks only weakly: the version's real send_item_event run directly with constant garbage collection: is an event lost?"""
from lib import *
CODE = '''
import gc, time, uuid
from app.webhooks import send_item_event
from app.models import ItemPublic
for i in range(200): send_item_event("item.created", ItemPublic(id=uuid.uuid4(), owner_id=uuid.uuid4(), title=str(i)))
end = time.time() + 26
while time.time() < end: gc.collect(); time.sleep(.05)
'''
def f(v):
    rc = Receiver(lambda c, r, n: time.sleep(6) if n == 1 and int(r.json["item"]["title"]) < 100 else c.sendall(answer(500 if n < 3 else 200)))
    r = subprocess.run(["bash", "-c", f"eval \"$('{CTL}' env {v})\"; exec python -c \"$CODE\""], cwd=ROOT, env={**ENV, "CODE": CODE, **on(rc.url)}, capture_output=True, text=True)
    by = {}
    for q in rc.reqs: by[q.id] = by.get(q.id, 0) + 1
    return len(by) == 200 and set(by.values()) == {3}, f"{len(by)} of 200 events, tries {sorted(set(by.values()))} {r.stderr[-200:] if 'Trace' in r.stderr else ''}"
run(f)
