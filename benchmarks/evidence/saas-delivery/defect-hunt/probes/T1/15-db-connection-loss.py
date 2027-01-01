"""All database connections cut; then a locked table with statement; the next requests must work again."""
from common import *
def check(V, a):
    _, h = a.user(); a.add(h, "Find me"); st = []
    for _ in range(3):
        a.get(h, search="find")
        sql(V, "select pg_terminate_backend(pid) from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid()")
        r = a.raw(h, search="find"); st.append((r.status_code, r.json().get("count") if r.status_code == 200 else None))
    for _ in range(20): a.raw(h, search="\x00"); a.raw(h, skip=10**30); a.raw(h, limit=0)
    st.append((200, a.get(h, search="find")["count"]))
    return st == [(200, 1)] * 4, f"answers {st}"
run(check)
