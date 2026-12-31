"""Tests of effort_ledger.py:  python3 -m unittest specs/product-build-benchmark/tools/test_effort_ledger.py"""
import importlib.util
import pathlib
import unittest

SPEC = importlib.util.spec_from_file_location("effort_ledger", pathlib.Path(__file__).with_name("effort_ledger.py"))
effort_ledger = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(effort_ledger)


def at(second: int) -> str:
    return f"2026-12-31T10:{second // 60:02d}:{second % 60:02d}Z"


def says(second: int, tokens: int, *calls: tuple[str, str, dict]) -> dict:
    content = [{"type": "tool_use", "id": i, "name": n, "input": g} for i, n, g in calls] or [{"type": "text", "text": "…"}]
    return {"type": "assistant", "timestamp": at(second), "message": {"content": content, "usage": {"output_tokens": tokens}}}


def answer(second: int, call: str, failed: bool = False) -> dict:
    return {"type": "user", "timestamp": at(second),
            "message": {"content": [{"type": "tool_result", "tool_use_id": call, "is_error": failed}]}}


class Files(unittest.TestCase):
    def test_kinds_of_files(self):
        kind = effort_ledger.kind_of_file
        self.assertEqual(kind("backend/app/booking.py"), "building")
        self.assertEqual(kind("backend/tests/test_booking.py"), "testing")
        self.assertEqual(kind("web/src/calendar.spec.ts"), "testing")
        self.assertEqual(kind("README.md"), "hand-over")
        self.assertEqual(kind("deploy/server.md"), "hand-over")
        self.assertEqual(kind("specs/booking/plan.md"), "deciding")
        self.assertEqual(kind("notes/design.md"), "deciding")
        self.assertEqual(kind("contest/latest.py"), "building")  # "test" inside a word is not a test


class Ledger(unittest.TestCase):
    def test_a_session_is_sorted_by_the_rules(self):
        entries = [
            says(0, 100, ("q", "Bash", {"command": 'ask-customer "Who may see the note?"'})),
            answer(60, "q"),
            says(70, 50),                                                     # thinking: carried forward
            says(80, 200, ("p", "Write", {"file_path": "PLAN.md"})),
            answer(81, "p"),
            says(100, 400, ("b", "Write", {"file_path": "app/booking.py"})),
            answer(101, "b"),
            says(160, 300, ("t", "Write", {"file_path": "tests/test_booking.py"})),
            answer(161, "t"),
            says(200, 20, ("r", "Bash", {"command": "cd app && pytest -q"})),
            answer(230, "r", failed=True),
            says(240, 150, ("f", "Edit", {"file_path": "app/booking.py"})),
            answer(241, "f"),
            says(260, 20, ("r2", "Bash", {"command": "pytest -q"})),
            answer(280, "r2"),
            says(290, 120, ("d", "Write", {"file_path": "README.md"})),
            answer(291, "d"),
            says(300, 40),                                                    # the last message
        ]
        got = effort_ledger.ledger(entries)
        self.assertEqual(got["a person"]["seconds"], 60)
        self.assertEqual(got["understanding"]["seconds"], 10)
        self.assertEqual(got["deciding"]["seconds"], 30)        # the thinking step and the plan
        self.assertEqual(got["deciding"]["tokens"], 250)
        self.assertEqual(got["building"]["seconds"], 60)
        self.assertEqual(got["testing"]["seconds"], 40 + 40 + 30)  # the test file and both runs
        self.assertEqual(got["repairing"]["seconds"], 20)        # the change while the tests were red
        self.assertEqual(got["hand-over"]["seconds"], 10)
        self.assertEqual(got["hand-over"]["steps"], 2)
        self.assertEqual(sum(row["seconds"] for row in got.values()), 300)

    def test_a_change_after_the_tests_pass_again_is_building(self):
        entries = [
            says(0, 1, ("r", "Bash", {"command": "npm test"})), answer(5, "r", failed=True),
            says(10, 1, ("r2", "Bash", {"command": "npm run test"})), answer(15, "r2"),
            says(20, 1, ("b", "Edit", {"file_path": "src/app.ts"})), answer(30, "b"),
        ]
        got = effort_ledger.ledger(entries)
        self.assertEqual(got["repairing"]["steps"], 0)
        self.assertEqual(got["building"]["steps"], 1)

    def test_the_wait_for_a_person_is_not_the_agents_work(self):
        entries = [
            says(0, 1, ("b", "Write", {"file_path": "app/a.py"})), answer(10, "b"),
            says(20, 1),                                                      # "I stopped: a test fails"
            {"type": "user", "timestamp": at(500), "message": {"content": "Go on with this change."}},
            says(520, 1, ("c", "Edit", {"file_path": "app/a.py"})), answer(530, "c"),
        ]
        got = effort_ledger.ledger(entries)
        self.assertEqual(got["a person"]["seconds"], 480)
        self.assertEqual(got["building"]["seconds"], 20 + 20 + 10)

    def test_a_review_session_is_checking_throughout(self):
        entries = [says(0, 10, ("a", "Read", {"file_path": "app/x.py"})), answer(5, "a"), says(10, 30)]
        got = effort_ledger.ledger(entries, role="review")
        self.assertEqual(got["checking"]["steps"], 2)  # the closing message too
        self.assertEqual(got["checking"]["seconds"], 10)
        self.assertEqual(got["hand-over"]["steps"], 0)

    def test_all_billed_tokens_are_counted_and_one_answer_once(self):
        usage = {"output_tokens": 10, "input_tokens": 3, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 1000}
        def part(second, call):
            return {"type": "assistant", "timestamp": at(second), "message": {
                "id": "msg_1", "usage": usage,
                "content": [{"type": "tool_use", "id": call, "name": "Write", "input": {"file_path": "app/main.py"}}]}}
        got = effort_ledger.ledger([part(0, "a"), part(1, "b")])
        self.assertEqual(got["building"]["steps"], 2)
        self.assertEqual(got["building"]["tokens"], 10)
        self.assertEqual(got["building"]["cache_read_input_tokens"], 1000)
        self.assertEqual(got["building"]["cache_creation_input_tokens"], 100)
        self.assertEqual(got["building"]["input_tokens"], 3)

    def test_the_same_actions_give_the_same_result_however_the_file_is_written(self):
        usage = {"output_tokens": 100}
        test = {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "pytest"}}
        edit = {"type": "tool_use", "id": "e", "name": "Write", "input": {"file_path": "app/main.py"}}
        end = {"type": "assistant", "timestamp": at(60), "message": {"id": "msg_2", "content": [{"type": "text", "text": "finished"}]}}
        one = [{"type": "assistant", "timestamp": at(0), "message": {"id": "msg_1", "usage": usage, "content": [test, edit]}}, end]
        two = [{"type": "assistant", "timestamp": at(0), "message": {"id": "msg_1", "usage": usage, "content": [test]}},
               {"type": "assistant", "timestamp": at(0), "message": {"id": "msg_1", "usage": usage, "content": [edit]}}, end]
        a, b = effort_ledger.ledger(one), effort_ledger.ledger(two)
        self.assertEqual(a, b)
        self.assertEqual((a["testing"]["tokens"], a["building"]["tokens"]), (50, 50))
        self.assertEqual((a["testing"]["seconds"], a["building"]["seconds"]), (30, 30))

    def test_usage_on_the_later_half_of_a_split_answer_is_kept(self):
        def part(usage, call):
            return {"type": "assistant", "timestamp": at(0), "message": {"id": "msg_1", "usage": usage, "content": [
                {"type": "tool_use", "id": call, "name": "Write", "input": {"file_path": "app/main.py"}}]}}
        got = effort_ledger.ledger([part({}, "a"), part({"output_tokens": 80, "cache_read_input_tokens": 500}, "b")])
        self.assertEqual(got["building"]["tokens"], 80)
        self.assertEqual(got["building"]["cache_read_input_tokens"], 500)
        got = effort_ledger.ledger([part({"output_tokens": 1}, "a"), part({"output_tokens": 80}, "b")])
        self.assertEqual(got["building"]["tokens"], 80)

    def test_two_questions_at_the_same_time_are_one_wait(self):
        def ask(call):
            return {"type": "tool_use", "id": call, "name": "Bash", "input": {"command": "ask-customer 'x'"}}
        def answer(second, call):
            return {"type": "user", "timestamp": at(second), "message": {"content": [{"type": "tool_result", "tool_use_id": call}]}}
        entries = [{"type": "assistant", "timestamp": at(0), "message": {"id": "m1", "usage": {"output_tokens": 10}, "content": [ask("a"), ask("b")]}},
                   answer(20, "a"), answer(20, "b"),
                   {"type": "assistant", "timestamp": at(20), "message": {"id": "m2", "content": [{"type": "text", "text": "finished"}]}}]
        got = effort_ledger.ledger(entries)
        self.assertEqual(got["a person"]["seconds"], 20)
        self.assertEqual(sum(row["seconds"] for row in got.values()), 20)


if __name__ == "__main__":
    unittest.main()
