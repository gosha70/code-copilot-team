"""R7: data at fe56 -> head -> records -> fe56 -> head -> base..; tables exactly those of today after the downgrade; alembic check; original runs on the result."""
from _lib import *
def al(name,*a):
    return subprocess.run(["bash","-c",f'eval "$({CTL} env {name})"; alembic {" ".join(a)}'],capture_output=True,text=True)
def dump(name,*a):
    s=subprocess.run(["docker","exec","hunt-T10","pg_dump","-U","postgres",*a,f"v_{name.lower()}"],capture_output=True,text=True).stdout
    return [l for l in s.splitlines() if not l.startswith(("\\restrict","\\unrestrict","--"))]
def t(name, c):
    ctl("reset",name); subprocess.run(["docker","exec","hunt-T10","createdb","-U","postgres",f"v_{name.lower()}"])
    v=V(name,start=False); r=al(name,"upgrade","fe56fa70289e"); c(r.returncode==0,r.stderr[-300:])
    v.sql("""insert into "user"(id,email,is_active,is_superuser,full_name,hashed_password,created_at) select gen_random_uuid(),'u'||g||'@example.com',g%3>0,g%5=0,case when g%2=0 then 'n' end,'h',case when g%4>0 then now() end from generate_series(1,3000) g""")
    v.sql("""insert into item(id,title,owner_id,created_at) select gen_random_uuid(),'t',id,created_at from "user", generate_series(1,3)""")
    s0,d0=dump(name,"--schema-only"),sorted(dump(name,"--data-only"))
    for rnd in range(2):
        r=al(name,"upgrade","head"); c(r.returncode==0,r.stderr[-300:]); c(len(v.sql("select id from \"user\""))>=3000,"users")
        if rnd==0: r=al(name,"check"); c.note("alembic check: "+("clean" if r.returncode==0 else (r.stdout+r.stderr)[-250:].replace("\n"," ")))
        v.sql("insert into adminaction (id,created_at,action,admin_id,admin_email,user_id,user_email,changed_fields) select gen_random_uuid(),now(),'created',id,email,id,email,'%s' from \"user\"" % ("[]" if v.sql("select data_type from information_schema.columns where table_name='adminaction' and column_name='changed_fields'")[0][0].startswith("json") else "{}"))
        r=al(name,"downgrade","fe56fa70289e"); c(r.returncode==0,r.stderr[-300:])
        c(dump(name,"--schema-only")==s0,"schema differs after downgrade"); c(sorted(dump(name,"--data-only"))==d0,"data differs after downgrade")
    r=al(name,"upgrade","fe56fa70289e:head","--sql"); c(r.returncode==0 and "CREATE TABLE adminaction" in r.stdout,"offline sql"); r=al(name,"heads"); c(len(r.stdout.strip().splitlines())==1,"heads "+r.stdout)
    r=al(name,"downgrade","base"); c(r.returncode==0,"to base "+r.stderr[-200:]); ctl("reset",name)
run(t)
