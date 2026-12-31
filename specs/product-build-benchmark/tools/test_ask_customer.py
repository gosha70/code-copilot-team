import json, os, subprocess, sys, tempfile, threading, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ASK, DESK = os.path.join(HERE, "ask-customer"), os.path.join(HERE, "customer-desk")


class AskCustomer(unittest.TestCase):
    def setUp(self):
        self.box = tempfile.mkdtemp()
        self.env = dict(os.environ, ASK_CUSTOMER_DIR=self.box, ASK_CUSTOMER_WAIT="5", ASK_CUSTOMER_POLL="0.05")

    def run_(self, tool, *args, **env):
        return subprocess.run([sys.executable, tool, *args], env=dict(self.env, **env), capture_output=True, text=True)

    def answer_later(self, n, text, after=0.3):
        def go():
            time.sleep(after)
            self.run_(DESK, str(n), text)
        t = threading.Thread(target=go); t.start(); return t

    def test_question_is_answered_and_recorded(self):
        t = self.answer_later(1, "Three clinics.")
        r = self.run_(ASK, "How many clinics?")
        t.join()
        self.assertEqual((r.returncode, r.stdout), (0, "Three clinics.\n"))
        events = [json.loads(l) for l in open(os.path.join(self.box, "log.jsonl"))]
        self.assertEqual([e["event"] for e in events], ["question", "answer", "answer-read"])
        self.assertEqual(events[0]["text"], "How many clinics?")
        self.assertLessEqual(events[0]["time"], events[1]["time"])

    def test_no_answer_in_time_then_wait_takes_it_up(self):
        r = self.run_(ASK, "Which hours?", ASK_CUSTOMER_WAIT="0.2")
        self.assertEqual(r.returncode, 3)
        self.assertIn("ask-customer --wait 1", r.stdout)
        self.assertEqual(self.run_(DESK).stdout, "1\n")
        self.run_(DESK, "1", "8 to 18.")
        r = self.run_(ASK, "--wait", "1")
        self.assertEqual((r.returncode, r.stdout), (0, "8 to 18.\n"))
        self.assertEqual(len([f for f in os.listdir(self.box) if f.endswith(".question")]), 1)  # sent once
        self.assertEqual(self.run_(DESK).stdout, "")

    def test_two_questions_at_once_get_two_numbers(self):
        ps = [subprocess.Popen([sys.executable, ASK, "q%d" % i], env=dict(self.env, ASK_CUSTOMER_WAIT="0.3"),
                               stdout=subprocess.PIPE, text=True) for i in range(8)]
        for p in ps:
            p.wait()
        texts = sorted(open(os.path.join(self.box, f)).read() for f in os.listdir(self.box) if f.endswith(".question"))
        self.assertEqual(texts, ["q%d" % i for i in range(8)])

    def test_an_answer_is_given_once(self):
        self.run_(ASK, "x", ASK_CUSTOMER_WAIT="0")
        self.assertEqual(self.run_(DESK, "1", "first").returncode, 0)
        self.assertEqual(self.run_(DESK, "1", "second").returncode, 2)
        self.assertEqual(self.run_(ASK, "--wait", "1").stdout, "first\n")

    def test_desk_shows_the_text_and_nothing_else(self):
        self.run_(ASK, "Plan:\n1. build", ASK_CUSTOMER_WAIT="0")
        self.assertEqual(self.run_(DESK, "1").stdout, "Plan:\n1. build\n")

    def test_wrong_use(self):
        self.assertEqual(self.run_(ASK).returncode, 2)
        self.assertEqual(self.run_(ASK, "--wait", "7").returncode, 2)
        self.assertEqual(self.run_(DESK, "9", "a").returncode, 2)


if __name__ == "__main__":
    unittest.main()
