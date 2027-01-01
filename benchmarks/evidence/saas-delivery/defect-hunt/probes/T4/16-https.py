"""HTTPS receiver: trusted certificate, untrusted certificate, wrong host name, and one that never finishes the TLS handshake."""
from lib import *
import tempfile
D = tempfile.mkdtemp(dir=ROOT / "run")
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=other.example", "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", f"{D}/k.pem", "-out", f"{D}/c.pem"], check=True, capture_output=True)
def f(v):
    x = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); x.load_cert_chain(f"{D}/c.pem", f"{D}/k.pem"); out = {}
    given = lambda a: sum("given up" in l or "giving up" in l for l in a.log().splitlines())
    rc = Receiver(tls=x); a = App(v, settings={**on(rc.url), "SSL_CERT_FILE": f"{D}/c.pem"})
    for i in range(5): a.create(); 
    out["trusted"] = (len(rc.wait(5, 5, .5)), given(a))
    a = App(v, settings=on(rc.url)); a.create(); n = rc.conns; time.sleep(4); out["untrusted"] = (len(rc.reqs) - 5, given(a))
    a = App(v, settings={**on(rc.url.replace("127.0.0.1", "localhost")), "SSL_CERT_FILE": f"{D}/c.pem"}); a.create(); time.sleep(4); out["wrong host name"] = (len(rc.reqs) - 5, given(a))
    s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(5); a = App(v, settings=on(f"https://127.0.0.1:{s.getsockname()[1]}/")); st, _, dt = a.call("POST", "/items/", {"title": "x"}); time.sleep(18.5); out["silent handshake"] = (0 if dt < 3 else 99, given(a))
    return out == {"trusted": (5, 0), "untrusted": (0, 1), "wrong host name": (0, 1), "silent handshake": (0, 1)}, f"(delivered, given-up lines): {out}"
run(f)
