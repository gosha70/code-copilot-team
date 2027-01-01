"""Restart/shutdown with 150 events pending on a hanging receiver: how long does the application need to stop, any traceback? (events may be lost)"""
from lib import *
import signal
def f(v):
    rc = Receiver(lambda c, r, n: time.sleep(40)); a = App(v, 2, {} if v == "original" else on(rc.url)); 
    with ThreadPoolExecutor(8) as ex: list(ex.map(lambda i: a.create(str(i)), range(150)))
    time.sleep(1); pids = a.pids(); pg = int((ROOT / "run" / f"{v}.pid").read_text()); n0 = len(a.log()); t = time.time(); os.killpg(pg, signal.SIGTERM)
    while a.pids() and time.time() - t < 20: time.sleep(.05)
    dt = time.time() - t; tail = a.log()[n0:]; b = App(v, 2, {}); b.create()
    return dt < 5 and "Traceback" not in tail, f"stopped in {dt:.1f} s, traceback: {'Traceback' in tail}; starts again"
run(f, original=True)
