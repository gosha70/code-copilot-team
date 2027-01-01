# odd but legal client: HTTP/1.0 request. The body must be the file; original: the same request on the list, compared with HTTP/1.1
from _lib import *
def f(a):
    uid, h = a.user(); a.seed(uid, 1500); path = "/items/?limit=2" if a.v == "original" else "/items/export"
    full = a.http.get(path, headers=h).content; k = a.raw(h, 1 << 20, path=path, ver="1.0"); b = b""
    while x := k.recv(1 << 16): b += x
    body = b.split(b"\r\n\r\n", 1)[1]
    return body == full, f"identical={body == full}, starts {body[:45]!r}"
run(f, ("A", "B", "C", "original"))
