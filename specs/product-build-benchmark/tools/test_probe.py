"""Tests of probe.py against a small server:  python3 -m unittest specs/product-build-benchmark/tools/test_probe.py"""
import contextlib
import http.server
import importlib.util
import io
import pathlib
import tempfile
import threading
import time
import unittest

SPEC = importlib.util.spec_from_file_location("probe", pathlib.Path(__file__).with_name("probe.py"))
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


class Clinic(http.server.BaseHTTPRequestHandler):
    """One slot. `safe` decides whether two can get it. /private needs a login. /login slows down after 3 tries."""
    safe, taken, tries, seen, lock = True, 0, 0, [], threading.Lock()

    def log_message(self, *args):
        pass

    def answer(self, status):
        self.send_response(status)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def do_GET(self):
        if self.path == "/private":
            return self.answer(200 if self.headers.get("Authorization") else 401)
        self.answer(200)

    def do_POST(self):
        cls = type(self)
        size = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(size).decode()
        if self.path == "/login":
            cls.tries += 1
            return self.answer(429 if cls.tries > 3 else 401)
        with cls.lock:
            cls.seen.append((self.headers.get("X-Patient"), body))
        if cls.safe:
            with cls.lock:
                free = cls.taken == 0
                cls.taken += free
        else:
            free = cls.taken == 0
            time.sleep(0.05)
            cls.taken += free
        self.answer(201 if free else 409)


class Probes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        http.server.ThreadingHTTPServer.request_queue_size = 64  # the default of 5 drops a burst of 20
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Clinic)
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Clinic.safe, Clinic.taken, Clinic.tries, Clinic.seen = True, 0, 0, []

    def run_probe(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(probe.main(list(argv)), 0)
        return out.getvalue()

    def file(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
        handle.write(text)
        handle.close()
        self.addCleanup(pathlib.Path(handle.name).unlink)
        return handle.name

    def test_race_shows_one_winner_on_a_safe_product(self):
        out = self.run_probe("race", self.base + "/book", "-d", '{"slot": 1}')
        self.assertIn("status 201: 1\n", out)
        self.assertIn("status 409: 19\n", out)
        self.assertEqual(Clinic.taken, 1)

    def test_race_shows_the_double_booking_of_an_unsafe_product(self):
        Clinic.safe = False
        out = self.run_probe("race", self.base + "/book", "-d", '{"slot": 1}')
        self.assertNotIn("status 201: 1\n", out)
        self.assertGreater(Clinic.taken, 1)

    def test_each_request_takes_its_own_line(self):
        tokens = self.file("anna\nbert\n")
        self.run_probe("race", self.base + "/book", "-n", "4", "-H", "X-Patient: {}", "-d", '{"by": "{}"}', "--each", tokens)
        self.assertEqual(sorted(Clinic.seen), sorted([("anna", '{"by": "anna"}'), ("bert", '{"by": "bert"}')] * 2))

    def test_repeat_shows_when_the_product_starts_to_refuse(self):
        out = self.run_probe("repeat", self.base + "/login", "-n", "5", "-d", "x")
        self.assertEqual([line.split()[2] for line in out.splitlines()[1:]], ["401", "401", "401", "429", "429"])

    def test_anon_marks_what_answers_without_a_login(self):
        out = self.run_probe("anon", self.file("# the routes\n/private\nGET /open\n"), "--base", self.base)
        private, opened = [line for line in out.splitlines() if "/private" in line or "/open" in line]
        self.assertNotIn("<-- look", private)
        self.assertIn("<-- look", opened)

    def test_load_counts_failures_and_times(self):
        out = self.run_probe("load", self.file("/open\n/private\n"), "--base", self.base, "-n", "3", "--seconds", "1")
        self.assertIn("95 of 100 within", out)
        self.assertRegex(out, r"failed: [1-9]\d* \{401: [1-9]")
        out = self.run_probe("load", self.file("/private\n"), "--base", self.base, "-n", "2", "--seconds", "1", "-H", "Authorization: x")
        self.assertIn("failed: 0", out)


if __name__ == "__main__":
    unittest.main()
