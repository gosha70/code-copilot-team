# A stand-in for the reviewer of a dry stage: an OpenAI-compatible endpoint on
# this machine. It passes every review except the second one, which it sends
# back once: python3 reviewer.py PORT starts it in the background.

import http.server
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

MODEL = "stand-in-reviewer"  # said with every answer: CCT's driver refuses a reviewer that does not
READY_SECONDS = 10
SENT_BACK = 2
PROBE = "Reviewer Readiness Probe"
FINDING = "FINDING|blocking|correctness|stand-in/phase-2.md|at the end|the part was not reviewed|say that it was\n"


class Reviewer(http.server.BaseHTTPRequestHandler):
    reviews = 0

    def do_GET(self):
        self.answer({"data": [{"id": MODEL}]})

    def do_POST(self):
        request = self.rfile.read(int(self.headers["Content-Length"])).decode()
        if PROBE not in request:
            Reviewer.reviews += 1
        failed = PROBE not in request and Reviewer.reviews == SENT_BACK
        text = (f"### Summary\nA scripted answer.\n\n### Findings\n{FINDING if failed else ''}\n"
                f"### Verdict\n{'FAIL' if failed else 'PASS'}\n")
        self.answer({"model": MODEL, "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                     "usage": {"prompt_tokens": 2000, "completion_tokens": 100}})

    def answer(self, payload):
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main(port, serve=""):
    if serve:
        http.server.ThreadingHTTPServer(("127.0.0.1", int(port)), Reviewer).serve_forever()
    server = subprocess.Popen([sys.executable, __file__, port, "serve"], start_new_session=True,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + READY_SECONDS
    while time.monotonic() < deadline and server.poll() is None:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models").close()
            print(server.pid)
            return
        except urllib.error.URLError:
            time.sleep(0.05)
    sys.exit("the stand-in reviewer did not start")


if __name__ == "__main__":
    main(*sys.argv[1:])
