"""created_at: with server process and database in other time zones the moments and the order are right and carry an offset."""
from _lib import *
import datetime as dt
def t(name, c):
    v=V(name,TZ="America/St_Johns"); v.sql(f"alter database v_{name.lower()} set timezone to 'Asia/Kathmandu'"); ids=[v.mk()["id"]]
    ctl("stop",name); v=V(name,fresh=False,TZ="Pacific/Auckland"); ids.append(v.mk()["id"]); r=v.recs()
    now=dt.datetime.now(dt.UTC); t_=[dt.datetime.fromisoformat(x["created_at"]) for x in r]
    c(all(x.tzinfo for x in t_),"no offset"); c(all(abs((now-x).total_seconds())<30 for x in t_ if x.tzinfo),f"times {[x['created_at'] for x in r]} now {now}"); c([x["user_id"] for x in r]==ids[::-1],"order"); c.note(r[0]["created_at"])
    v.sql(f"alter database v_{name.lower()} reset timezone")
run(t)
