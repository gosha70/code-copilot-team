# items added, changed and deleted while the file is being sent: untouched items appear exactly once, also when border items vanish
from _lib import *
def f(a):
    uid, h = a.user(); a.seed(uid, 30000, title="repeat('t',240)||i", desc="repeat('d',250)")
    k = a.raw(h); first = k.recv(4096); time.sleep(1.5)
    with a.db() as c:
        ids = [str(x[0]) for x in c.execute("select id from item where owner_id=%s order by created_at desc, id desc", (uid,))]
        gone = set(ids[999::1000]) | set(ids[1000::1000]); c.execute("delete from item where id = any(%s::uuid[])", (list(gone),))
        c.execute("update item set title='changed' where id = any(%s::uuid[])", (ids[25000:25100],))
    for _ in range(20): a.http.post("/items/", headers=h, json={"title": "new"}).raise_for_status()
    b = first
    while not b.endswith(b"\r\n0\r\n\r\n"):
        x = k.recv(1 << 16)
        if not x: break
        b += x
    body = b.split(b"\r\n\r\n", 1)[1]; out = b""
    while body:
        n, body = body.split(b"\r\n", 1); n = int(n, 16)
        if not n: break
        out += body[:n]; body = body[n + 2:]
    R = rows(out.decode())[1:]; got = [x[0] for x in R]; keep = [i for i in ids if i not in gone]; s = set(got)
    miss = [i for i in keep if i not in s]; dup = len(got) - len(s)
    return not miss and not dup and [i for i in got if i not in gone] == keep, f"missing {len(miss)}, duplicate {dup}, rows {len(got)}, order kept"
run(f)
