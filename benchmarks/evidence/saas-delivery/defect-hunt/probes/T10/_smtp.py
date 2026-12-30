"""Small SMTP server: keeps the mails, can be slow or refuse."""
import socketserver, threading, time
class Smtp:
    def __init__(self, delay=0, refuse=False): self.delay, self.refuse, self.mails, self.conns = delay, refuse, [], 0
    def __enter__(self):
        me = self
        class H(socketserver.StreamRequestHandler):
            def handle(self):
                me.conns += 1
                w = lambda s: self.wfile.write(s.encode()+b"\r\n")
                try:
                    if me.delay: time.sleep(me.delay)
                    w("220 hi")
                    while True:
                        l = self.rfile.readline()
                        if not l: return
                        k = l[:4].upper()
                        if k in (b"EHLO", b"HELO"): w("250 hi")
                        elif k == b"DATA":
                            w("354 go"); d = b""
                            while True:
                                x = self.rfile.readline()
                                if not x or x == b".\r\n": break
                                d += x
                            me.mails.append((getattr(self,"rcpt",None), d)); w("250 ok")
                        elif k == b"QUIT": w("221 bye"); return
                        elif k == b"RCPT" and me.refuse: w("550 no such user")
                        else:
                            if k == b"RCPT": self.rcpt = l.strip()
                            w("250 ok")
                except OSError: pass
        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self.s = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H); self.s.daemon_threads = True
        self.port = self.s.server_address[1]; threading.Thread(target=self.s.serve_forever, daemon=True).start(); return self
    def __exit__(self, *a): self.s.shutdown(); self.s.server_close()
