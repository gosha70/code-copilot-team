# R6: export of 200 MB; client takes 64 KB and pauses: rows read from the database, connections/transactions held, memory
from _lib import *
def f(a):
    uid, h = a.user(); N = 100000   # 2 x 255 characters of 4 bytes = 2 KB per item
    a.seed(uid, N, title="repeat('😀',255)", desc="repeat('😀',255)")
    def read():
        with a.db() as c:
            c.execute("select pg_stat_force_next_flush()"); return c.execute("select coalesce(idx_tup_fetch,0)+coalesce(seq_tup_read,0) from pg_stat_user_tables where relname='item'").fetchone()[0]
    time.sleep(11); r0, m0 = read(), a.rss()
    k = a.raw(h, 65536); b = b""
    while len(b) < 65536: b += k.recv(8192)
    time.sleep(6)
    busy = a.conns("state<>'idle'"); m1 = a.rss()
    time.sleep(7)    # an idle Postgres backend publishes its statistics after 10 s at the latest (no list request here: it counts all rows)
    r1 = read(); k.close()
    frac = (r1 - r0) / N
    first = b.count(b"\r\n")
    return frac < .5 and busy == 0 and m1 - m0 < 60 and first > 5, f"read {frac:.1%} of the rows, {busy} busy connections, memory +{m1-m0:.0f} MB, {first} lines received"
run(f)
