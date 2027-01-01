import glob,os,re,shutil,subprocess,random,json,sys
H=sys.argv[1]; R=os.getcwd()+'/'  # run from the root of this repository
B=R+'benchmarks/evidence/saas-delivery/small-run/attempts/'
rng=random.SystemRandom(); key={}
SKIP=re.compile(r'(\.md$|^specs/|^\.cct|/tests/|^frontend/|^\.github/|openapi\.json$|automation\.json$)')
for t in ('T1','T4','T7','T8','T9','T10'):
    arms=['plain','plain-recheck','cct']; rng.shuffle(arms); W=f'{H}/work/{t}'; os.makedirs(W)
    shutil.copy(R+f'benchmarks/adapters/saas_delivery/tasks/{t}/brief.md',W+'/brief.md')
    def tree(dst):
        shutil.copytree(f'{H}/base',dst,ignore=shutil.ignore_patterns('.git','.venv','frontend','img','*.md','tests','.github','htmlcov','__pycache__','bun.lock'))
    tree(W+'/original')
    for lab,arm in zip('ABC',arms):
        key[f'{t}-{lab}']=arm; dst=f'{W}/{lab}'; tree(dst)
        p=[x for x in glob.glob(B+f'*-{t}-r1-{arm}-s1/run/*/*/*/diff.patch')]; assert len(p)==1
        chunks=re.split(r'(?m)^(?=diff -urN )',open(p[0]).read()); keep=[]
        for c in chunks:
            m=re.search(r'(?m)^\+\+\+ b/([^\t\n]+)',c)
            if m and not SKIP.search(m.group(1)): keep.append(re.sub(r'(?m)^(---|\+\+\+) ([^\t\n]+)\t.*$',r'\1 \2',c))
        r=subprocess.run(['patch','-p1','-s','--no-backup-if-mismatch'],cwd=dst,input=''.join(keep),text=True,capture_output=True)
        assert r.returncode==0,(t,arm,r.stdout,r.stderr)
        for f in glob.glob(dst+'/backend/app/alembic/versions/*.py'):   # generation times differ by arm
            s=open(f).read(); open(f,'w').write(re.sub(r'(?m)^Create Date: .*$','Create Date: removed',s) if 'fe56fa70289e' in s and 'fe56fa70289e' not in os.path.basename(f) else s)
    assert not subprocess.run(['grep','-rliE','code.copilot|\\bcct\\b|requested-feature|ADR-[0-9]|FR-0',W+'/A',W+'/B',W+'/C'],capture_output=True,text=True).stdout.strip() or print(t,'telling words present')
json.dump(key,sys.stdout)
