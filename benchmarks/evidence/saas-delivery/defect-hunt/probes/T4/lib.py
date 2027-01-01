"""Shared helpers (stdlib only): start a version with a programmable raw-socket webhook receiver, and talk to its API."""
import hashlib, hmac, http.client, json, os, re, socket, ssl, subprocess, sys, threading, time, traceback, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CTL = str(ROOT.parent.parent / "ctl")
SECRET = "s3cret-kéy"
ENV = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}


def ctl(*args, check=True, timeout=120, env=None):
    r = subprocess.run([CTL, *map(str, args)], cwd=ROOT, env={**ENV, **(env or {})}, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f"ctl {args}: {r.stdout[-1500:]} {r.stderr[-500:]}")
    return r


class Req:
    def __init__(s, t, line, headers, body):
        s.t, s.line, s.headers, s.body = t, line, headers, body  # headers: list of (lower name, value)
        s.path = line.split(" ")[1] if " " in line else ""
        s.answered = None; s.note = ""
    def h(s, name):
        v = [b for a, b in s.headers if a == name]
        return v[0] if len(v) == 1 else (None if not v else v)
    @property
    def json(s): return json.loads(s.body)
    @property
    def id(s): return s.json["id"]
    def sig_ok(s, secret=SECRET):
        return s.h("x-webhook-signature") == "sha256=" + hmac.new(secret.encode(), s.body, hashlib.sha256).hexdigest()


def answer(status=200, body=b"", extra=b"", close=True):
    return (f"HTTP/1.1 {status} X\r\nContent-Length: {len(body)}\r\n" + ("Connection: close\r\n" if close else "")).encode() + extra + b"\r\n" + body


class Receiver:
    """behave(conn, req, nth_try_of_this_event) sends whatever it wants; the connection is closed after it returns."""
    def __init__(s, behave=None, host="127.0.0.1", tls=None, backlog=1024):
        s.behave = behave or (lambda c, r, n: c.sendall(answer()))
        s.reqs, s.lock, s.conns, s.open, s.maxopen, s.tls = [], threading.Lock(), 0, 0, 0, tls
        s.sock = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET); s.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.sock.bind((host, 0)); s.sock.listen(backlog); s.port = s.sock.getsockname()[1]
        s.url = f"http{'s' if tls else ''}://{'[%s]' % host if ':' in host else host}:{s.port}/hook"
        s.stopped = False
        threading.Thread(target=s._accept, daemon=True).start()
    def _accept(s):
        while not s.stopped:
            try: c, _ = s.sock.accept()
            except OSError: return
            with s.lock: s.conns += 1; s.open += 1; s.maxopen = max(s.maxopen, s.open)
            threading.Thread(target=s._one, args=(c, time.time()), daemon=True).start()
    def _one(s, c, t):
        try:
            if s.tls: c = s.tls.wrap_socket(c, server_side=True)
            buf = b""
            while b"\r\n\r\n" not in buf:
                d = c.recv(65536)
                if not d: return
                buf += d
            head, body = buf.split(b"\r\n\r\n", 1)
            lines = head.decode("latin1").split("\r\n")
            hs = [(a.strip().lower(), b.strip()) for a, b in (l.split(":", 1) for l in lines[1:])]
            n = int(dict(hs).get("content-length", 0))
            while len(body) < n:
                d = c.recv(65536)
                if not d: return
                body += d
            r = Req(t, lines[0], hs, body)
            with s.lock:
                s.reqs.append(r); nth = sum(1 for q in s.reqs if q.body == body)
            s.behave(c, r, nth)
            r.answered = time.time()
        except OSError as e:
            pass
        finally:
            with s.lock: s.open -= 1
            try: c.close()
            except OSError: pass
    def wait(s, n, timeout=10, settle=0.0):
        end = time.time() + timeout
        while time.time() < end and len(s.reqs) < n: time.sleep(.02)
        time.sleep(settle); return list(s.reqs)
    def of(s, item_id=None, event=None):
        return [r for r in list(s.reqs) if (not item_id or r.json["item"]["id"] == item_id) and (not event or r.json["event"] == event)]
    def close(s): s.stopped = True; s.sock.close()


class App:
    def __init__(s, v, workers=1, settings=None, env=None):
        s.v = v; s.settings = settings or {}
        ctl("start", v, workers, *[f"{k}={x}" for k, x in s.settings.items()], env=env)
        s.base = ctl("url", v).stdout.strip(); u = urllib.parse.urlparse(s.base); s.addr = (u.hostname, u.port)
        s.token = s.login("admin@example.com", "changethis")
    def call(s, method, path, body=None, token=None, timeout=60, raw=False):
        """returns (status, parsed body, seconds)"""
        c = http.client.HTTPConnection(*s.addr, timeout=timeout); t = time.time()
        h = {"Authorization": f"Bearer {token or s.token}"} if (token or getattr(s, "token", None)) else {}
        if body is not None and not isinstance(body, (bytes, str)): body = json.dumps(body); h["Content-Type"] = "application/json"
        elif body is not None: h["Content-Type"] = "application/json" if raw else "application/x-www-form-urlencoded"
        try:
            c.request(method, "/api/v1" + path, body, h); r = c.getresponse(); d = r.read()
        finally: c.close()
        try: d = json.loads(d)
        except ValueError: pass
        return r.status, d, time.time() - t
    def login(s, user, pw):
        st, d, _ = s.call("POST", "/login/access-token", urllib.parse.urlencode({"username": user, "password": pw}))
        assert st == 200, (st, d); return d["access_token"]
    def user(s):
        e = f"u{time.time_ns()}@example.com"
        st, d, _ = s.call("POST", "/users/", {"email": e, "password": "password123"}); assert st == 200, d
        return d, s.login(e, "password123")
    def create(s, title="t", **kw):
        st, d, dt = s.call("POST", "/items/", {"title": title, **kw}); assert st == 200, (st, d); return d
    def log(s): return (ROOT / "run" / f"{s.v}.log").read_text(errors="replace")
    def pids(s):
        pg = (ROOT / "run" / f"{s.v}.pid").read_text().strip()
        out = subprocess.run(["ps", "-eo", "pid,pgid,args"], capture_output=True, text=True).stdout
        return [int(l.split()[0]) for l in out.splitlines()[1:] if l.split()[1] == pg]
    def psql(s, q): return ctl("psql", s.v, "-tAc", q).stdout.strip()


def on(url, secret=SECRET): return {"WEBHOOK_URL": url, "WEBHOOK_SECRET": secret}


def run(fn, versions="ABC", original=False, parallel=True, stop=True):
    """fn(version) -> (ok, text)."""
    vs = list(versions) + (["original"] if original else [])
    if sys.argv[1:]: vs = sys.argv[1:]
    def one(v):
        try: ok, text = fn(v)
        except Exception as e:
            ok, text = None, "".join(traceback.format_exception(e))[-900:]
        if stop: ctl("stop", v, check=False)
        return f"{v}: {'ERROR (probe)' if ok is None else 'PASS' if ok else 'FAIL'} {text}"
    if parallel:
        with ThreadPoolExecutor(4) as ex:
            for l in ex.map(one, vs): print(l, flush=True)
    else:
        for v in vs: print(one(v), flush=True)
