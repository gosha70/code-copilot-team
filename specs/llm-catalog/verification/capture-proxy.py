"""A refusing proxy for the #540 capture.

Every request that reaches it is answered 403 and closed, so nothing a run
sends through it goes anywhere. The host each one was meant for (the CONNECT
target, or the host of an absolute URL) is appended to a JSON-lines log, which
shows where a session that names no endpoint of its own was heading.

Given a certificate and a key, it also answers a CONNECT, completes the TLS
handshake itself and logs the request's path before the same 403, for a run
that has to show what a URL it cannot name carries. For a token request
(/v1/oauth/token) it reads the whole body first and logs the capture-*
sentinels in it. Nothing is forwarded in either mode.

Usage: capture-proxy.py <log.jsonl> <port-file> [<cert.pem> <key.pem>]
The port is chosen by the system and written to <port-file>.
"""

from __future__ import annotations

import json
import re
import socketserver
import ssl
import sys
from urllib.parse import urlsplit


class Handler(socketserver.StreamRequestHandler):
    log_path = ""
    tls = None

    def handle(self) -> None:
        line = self.rfile.readline(4096).decode("latin-1", "replace").strip()
        parts = line.split()
        target = ""
        if len(parts) >= 2:
            target = parts[1] if parts[0].upper() == "CONNECT" else (urlsplit(parts[1]).netloc or parts[1])
        entry = {"method": parts[0] if parts else "", "target": target}
        refusal = b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
        if self.tls is None or entry["method"].upper() != "CONNECT":
            self._log(entry)
            self.wfile.write(refusal)
            return
        while self.rfile.readline(4096) not in (b"\r\n", b""):
            pass
        self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        with self.tls.wrap_socket(self.connection, server_side=True) as secure:
            data = secure.recv(4096)
            while b"\r\n\r\n" not in data and len(data) < 65536:
                chunk = secure.recv(4096)
                if not chunk:
                    break
                data += chunk
            head, _, body = data.partition(b"\r\n\r\n")
            request = head.decode("latin-1", "replace").split("\r\n")[0].split()
            path = request[1] if len(request) > 1 else ""
            length = re.search(rb"(?i)content-length:\s*(\d+)", head)
            while path.startswith("/v1/oauth/token") and length and len(body) < int(length.group(1)) and len(body) < 65536:
                chunk = secure.recv(4096)
                if not chunk:
                    break
                body += chunk
            marked = sorted(set(re.findall(r"capture-[A-Za-z0-9_-]+", body.decode("latin-1", "replace"))))
            self._log(dict(entry, path=path, body_marked=marked))
            secure.sendall(refusal)

    def _log(self, entry: dict) -> None:
        with open(self.log_path, "a", encoding="utf-8") as fp:
            fp.write(json.dumps(entry, sort_keys=True) + "\n")


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> int:
    if len(sys.argv) not in (3, 5):
        print(__doc__, file=sys.stderr)
        return 2
    Handler.log_path = sys.argv[1]
    if len(sys.argv) == 5:
        Handler.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        Handler.tls.load_cert_chain(sys.argv[3], sys.argv[4])
        Handler.rbufsize = 0
    server = Server(("127.0.0.1", 0), Handler)
    with open(sys.argv[2], "w", encoding="utf-8") as fp:
        fp.write(str(server.server_address[1]))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
