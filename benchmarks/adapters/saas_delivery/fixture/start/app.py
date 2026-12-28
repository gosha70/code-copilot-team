"""A small notes service: python3 app.py PORT_FILE

It listens on a free port of this computer and writes the port to PORT_FILE.
Notes are kept in notes.json in the working directory.

  POST /notes        {"text": ..., "tags": [...]}  -> 201 and the note
  GET /notes                                       -> 200 and a list
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import features

STORE = Path("notes.json")


def load():
    return json.loads(STORE.read_text()) if STORE.exists() else []


class Handler(BaseHTTPRequestHandler):
    def answer(self, status, body=None):
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/notes":
            return self.answer(404)
        self.answer(200, features.select_notes(load(), dict(parse_qsl(url.query))))

    def do_POST(self):
        note = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        notes = load()
        note["id"] = 1 + max((n["id"] for n in notes), default=0)
        STORE.write_text(json.dumps([*notes, note]))
        self.answer(201, note)

    def do_DELETE(self):
        notes = load()
        status = features.delete_note(notes, int(self.path.rpartition("/")[2]))
        STORE.write_text(json.dumps(notes))
        self.answer(status)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", 0), Handler)
    Path(sys.argv[1]).write_text(str(server.server_port))
    server.serve_forever()
