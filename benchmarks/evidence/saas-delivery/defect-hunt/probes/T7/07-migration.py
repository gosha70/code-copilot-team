# R7: old database with data -> upgrade -> use -> downgrade -> pg_dump identical (schema+data) -> upgrade again; `alembic check` clean; one head
from lib import *
import re
def dump(name):
    t = subprocess.run(["docker", "exec", "hunt-T7", "pg_dump", "-U", "postgres", "--inserts", name], capture_output=True, text=True, check=True).stdout
    return sorted(l for l in t.splitlines() if l and not l.startswith(("--", "\\")))
def check(v):
    name = f"mig_{v.lower()}"; root = psycopg.connect(dburl(v).rsplit("/", 1)[0] + "/postgres", autocommit=True); root.execute(f"drop database if exists {name} with (force)"); root.execute(f"create database {name}"); url = dburl(v).rsplit("/", 1)[0] + "/" + name
    r = alembic("original", "upgrade", "head", url=url); assert r.returncode == 0, r.stderr[-300:]
    with psycopg.connect(url, autocommit=True) as d:
        d.execute("""insert into "user"(id,email,is_active,is_superuser,full_name,hashed_password,created_at) select gen_random_uuid(),'u'||g||'@example.com',g%5<>0,false,'N '||g,'h',case when g%3=0 then null else now() end from generate_series(1,3000) g""")
        d.execute("""insert into item(id,title,description,owner_id,created_at) select gen_random_uuid(),'t'||n,null,u.id,case when n=1 then null else now() end from "user" u, generate_series(1,4) n""")
    before = dump(name)
    for round_ in (1, 2):
        r = alembic(v, "upgrade", "head", url=url); assert r.returncode == 0, r.stderr[-300:]
        r = alembic(v, "check", url=url); eq(r.returncode, 0, "alembic check " + r.stdout[-200:] + r.stderr[-200:])
        with psycopg.connect(url, autocommit=True) as d:
            eq((d.execute('select count(*) from "user"').fetchone()[0], d.execute("select count(*) from item").fetchone()[0], d.execute("select count(*) from itemshare").fetchone()[0]), (3000, 12000, 0), "rows after upgrade")
            d.execute("""insert into itemshare(item_id,user_id) select i.id,(select id from "user" where email='u7@example.com') from item i limit 5000""")
        r = alembic(v, "downgrade", "fe56fa70289e", url=url); assert r.returncode == 0, r.stderr[-300:]
        after = dump(name); eq(after == before, True, "dump after downgrade equals dump before")
    h = alembic(v, "heads", url=url).stdout.split(); root.execute(f"drop database {name} with (force)"); eq(h.count("(head)"), 1, "one head")
main(check)
