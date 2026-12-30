"""R4 under load: 90 simultaneous PATCH calls on one process. A call answered 5xx must have left neither the change nor a record."""
from _lib import *
def t(name, c):
    v = V(name); N=90
    us=[v.mk()["id"] for _ in range(N)]
    def f(uid):
        def g():
            t0=time.time()
            try: s=v.req("PATCH",f"/users/{uid}",json={"full_name":"new"}).status_code
            except Exception as e: s=type(e).__name__
            return uid,s,time.time()-t0
        return g
    r=par([f(u) for u in us])
    ch={str(x[0]) for x in v.sql("select id from \"user\" where full_name='new'")}
    rec={str(x[0]) for x in v.sql("select user_id from adminaction where action='updated'")} if name!="original" else ch
    fail=[u for u,s,_ in r if s!=200]
    c(ch==rec,"change and record differ"); c(all(u in rec for u,s,_ in r if s==200),"success without record")
    left=[u for u in fail if u in rec]
    c(not left, f"{len(left)} of {len(fail)} failed calls left {'the change' if name=='original' else 'the change and a record'}")
    codes={}
    for _,s,_ in r: codes[s]=codes.get(s,0)+1
    c.note(f"codes {codes}, slowest {max(x[2] for x in r):.1f}s")
run(t, ALL+["original"], together=True)
