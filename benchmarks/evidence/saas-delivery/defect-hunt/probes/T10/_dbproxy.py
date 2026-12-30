"""TCP proxy in front of Postgres. arm(): after the next COMMIT that ends a write of a user, that answer still goes through,
then every connection is cut and new ones are refused until heal(). cut_before=True cuts before the COMMIT reaches the database."""
import socket, threading
class DbProxy:
    def __init__(self, port): self.up=port; self.armed=False; self.down=False; self.before=False; self.conns=[]; self.fired=False
    def __enter__(self):
        self.l=socket.socket(); self.l.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); self.l.bind(("127.0.0.1",0)); self.l.listen(100); self.port=self.l.getsockname()[1]
        threading.Thread(target=self.loop,daemon=True).start(); return self
    def __exit__(self,*a): self.l.close(); self.cut()
    def arm(self,before=False): self.before=before; self.fired=False; self.armed=True
    def heal(self): self.down=False; self.armed=False
    def cut(self):
        for s in self.conns:
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass
        self.conns=[]
    def loop(self):
        while True:
            try: a,_=self.l.accept()
            except OSError: return
            if self.down: a.close(); continue
            b=socket.create_connection(("127.0.0.1",self.up)); self.conns+=[a,b]; st={"write":False,"commit":False}
            threading.Thread(target=self.c2s,args=(a,b,st),daemon=True).start(); threading.Thread(target=self.s2c,args=(a,b,st),daemon=True).start()
    def c2s(self,a,b,st):
        try:
            while d:=a.recv(65536):
                if b'INSERT INTO "user"' in d or b'UPDATE "user"' in d or b'DELETE FROM "user"' in d: st["write"]=True
                if self.armed and st["write"] and b"COMMIT" in d:
                    self.armed=False
                    if self.before: self.fired=self.down=True; self.cut(); return
                    st["commit"]=True
                b.sendall(d)
        except OSError: pass
        finally: self.end(a,b)
    def s2c(self,a,b,st):
        try:
            while d:=b.recv(65536):
                if st["commit"]:      # refuse new connections and cut the idle ones first, then hand over the answer
                    self.down=self.fired=True; mine=(a,b); rest=[s for s in self.conns if s not in mine]; self.conns=rest; self.cut(); self.conns=[a,b]
                a.sendall(d)
                if st["commit"]:
                    import time; time.sleep(.05); self.cut(); return
        except OSError: pass
        finally: self.end(a,b)
    def end(self,a,b):
        for s in (a,b):
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass
