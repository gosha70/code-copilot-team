"""A refusing proxy for the #540 capture.

Every request that reaches it is answered 403 and closed, so nothing a run
sends through it goes anywhere. The host each one was meant for (the CONNECT
target, or the host of an absolute URL) is appended to a JSON-lines log, which
shows where a session that names no endpoint of its own was heading.

Usage: capture-proxy.py <log.jsonl> <port-file>
The port is chosen by the system and written to <port-file>.
"""

from __future__ import annotations

import json
import socketserver
import sys
from urllib.parse import urlsplit


class Handler(socketserver.StreamRequestHandler):
    log_path = ""

    def handle(self) -> None:
        line = self.rfile.readline(4096).decode("latin-1", "replace").strip()
        parts = line.split()
        target = ""
        if len(parts) >= 2:
            target = parts[1] if parts[0].upper() == "CONNECT" else (urlsplit(parts[1]).netloc or parts[1])
        with open(self.log_path, "a", encoding="utf-8") as fp:
            fp.write(json.dumps({"method": parts[0] if parts else "", "target": target}, sort_keys=True) + "\n")
        self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    Handler.log_path = sys.argv[1]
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
