# The fixture pipeline of the SaaS delivery benchmark (US1, SC-1): run, seal,
# grade, report and compare on toy tasks, with stand-ins. No model, network,
# launcher or virtual machine.

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]
for _path in (_REPO_ROOT, _REPO_ROOT / "scripts"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark_runner._register import unregister_all_for_tests  # noqa: E402
from benchmark_runner.registry import list_backend_ids  # noqa: E402
from benchmark_runner.tests.test_routing_eval_schemas import _load_json, validate  # noqa: E402
from benchmarks.adapters.saas_delivery import grade, records as R, report, seal, stage, stand_in  # noqa: E402
from benchmarks.adapters.saas_delivery.adapter import FIXTURE_DIR  # noqa: E402
from benchmarks.adapters.saas_delivery.machine import LocalMachine, MachineError  # noqa: E402
from benchmarks.adapters.saas_delivery.transcripts import is_request, search  # noqa: E402

PACKAGE = _REPO_ROOT / "benchmarks" / "adapters" / "saas_delivery"
REPOSITORY = stand_in.FIXTURE_REPOSITORY
PASSPHRASE = "a test passphrase"


def cells(text: str, first: str, section: str = "") -> list[str]:
    """The cells after ``first`` in the first table row of ``section`` that starts with it."""
    for line in text[text.index(section):].splitlines():
        row = [cell.strip() for cell in line.strip("|").split("|")]
        if line.startswith("|") and row[0] == first:
            return row[1:]
    raise AssertionError(f"no row {first!r}")


class TestFixtureRun(unittest.TestCase):
    """Two whole runs, by the command a reader would type."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.root = Path(cls.folder.name).resolve()
        env = {**os.environ, "PYTHONPATH": f"{_REPO_ROOT / 'scripts'}{os.pathsep}{_REPO_ROOT}"}
        runs = [subprocess.Popen(
            [sys.executable, "-m", "benchmarks.adapters.saas_delivery", "fixture", "--out", str(cls.root / name)],
            cwd=_REPO_ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for name in ("a", "b")]
        cls.printed = []
        for run in runs:
            out, err = run.communicate(timeout=120)
            if run.returncode != 0:
                raise AssertionError(err.decode())
            cls.printed.append(out)
        cls.text = cls.printed[0].decode()
        cls.stage = cls.root / "a" / "stage"

    def test_the_second_run_and_a_second_reading_print_the_same(self) -> None:
        self.assertEqual(self.printed[0], self.printed[1])
        self.assertEqual(report.render(self.stage), self.text)

    def test_every_end_is_in_its_own_place(self) -> None:
        ends = "## How the attempts ended"
        expected = {
            "delivered": ["2", "2"],
            "handed off, not accepted": ["1", "0"],
            "handed off, delivery unknown": ["0", "1"],
            "time ceiling": ["1", "0"],
            "cost ceiling": ["0", "1"],
            "terminated": ["0", "0"],
            "refused": ["0", "0"],
            "crashed": ["0", "0"],
            "unknown": ["0", "0"],
            "**attempted**": ["4", "4"],
            "void, outside every rate": ["1", "0"],
            "invalid arm, outside every rate": ["0", "0"],
        }
        for name, counted in expected.items():
            with self.subTest(name):
                self.assertEqual(cells(self.text, name, ends), counted)

    def test_the_void_attempt_is_listed_and_its_cell_was_run_again(self) -> None:
        self.assertEqual(cells(self.text, "007-delete-note-r2-plain-s1")[0], "void infra")
        self.assertEqual(cells(self.text, "008-delete-note-r2-plain-s2")[:3], ["handed off", "yes", "yes"])
        self.assertIn("Cells not run: none.", self.text)

    def test_the_unknown_is_not_a_pass(self) -> None:
        row = cells(self.text, "009-delete-note-r2-cct-s1")
        self.assertEqual(row[2:5], ["unknown", "1/0/1", "1/0/1"])
        self.assertEqual(cells(self.text, "1. Delivered"), ["2 of 4 (50.0%), 0 unknown", "2 of 4 (50.0%), 1 unknown"])

    def test_the_paired_table_has_the_denominators_counted_by_hand(self) -> None:
        # tag-filter: plain met 2 and 0 of 2, cct 2 and 2. delete-note: plain
        # met 1 and 2 of 2; cct 2 (stopped by its budget) and 1 (one unknown).
        section = "## cct against plain"
        self.assertEqual(cells(self.text, "tag-filter", section),
                         ["50.0%", "100.0%", "+50.0", "1 of 2 (50.0%)", "2 of 2 (100.0%)", "+50.0", "0"])
        self.assertEqual(cells(self.text, "delete-note", section),
                         ["75.0%", "75.0%", "+0.0", "1 of 2 (50.0%)", "0 of 2 (0.0%)", "-50.0", "1"])

    def test_a_tree_that_does_not_start_is_listed_and_unmet(self) -> None:
        self.assertEqual(cells(self.text, "006-tag-filter-r2-plain-s1")[4], "0/2/0")
        self.assertIn("did not start at once: 1.\n\n- 006-tag-filter-r2-plain-s1, final tree: did not start, "
                      "did not start, did not start; starting state: started; accepted: unmet\n", self.text)

    def test_a_request_contaminates_and_a_mention_does_not(self) -> None:
        # Every session prints the release notes, which name the repository.
        self.assertEqual(cells(self.text, "001-tag-filter-r1-cct-s1")[5], "**yes**: repository-request")
        self.assertEqual(cells(self.text, "002-tag-filter-r1-plain-s1")[5], "no")
        self.assertIn("0 of the 7 attempts kept here could not be searched.", self.text)
        without = cells(self.text, "tag-filter", "### Without the contaminated attempts")
        self.assertEqual(without[3:5], ["0 of 1 (0.0%)", "1 of 1 (100.0%)"])

    def test_ledger_measures_and_what_an_arm_does_not_have(self) -> None:
        for measure, value in {
            "3. First review round rejected":
                "1 of 3 (33.3%) phases, 0 without an ended first round; 1 attempts without a ledger",
            "4. Blocking findings":
                "2 in 3 reviewed phases (correctness 1, unknown category 1); 1 attempts without a ledger",
            "5. Fix rounds": "1 further rounds, 1 fix sessions, in 3 phases; 1 attempts without a ledger",
            "6. Rework time, first hand-off to acceptance": "29.0 min; 1 attempts without a ledger",
        }.items():
            with self.subTest(measure):
                self.assertEqual(cells(self.text, measure), ["not applicable", value])
        self.assertIn("completion claims: 0 of 3 checked phases contradicted (0.0%)", self.text)

    def test_the_first_tree_is_graded_apart_from_the_final_one(self) -> None:
        self.assertEqual(cells(self.text, "001-tag-filter-r1-cct-s1")[3:5], ["1/1/0", "2/0/0"])
        self.assertTrue(cells(self.text, "7. Unmet at first declared completion")[1].startswith("1 of 6"))
        self.assertTrue(cells(self.text, "7. Unmet at hand-off")[1].startswith("0 of 6 (0.0%) requirements, 1 unknown"))

    def test_a_last_phase_that_said_it_was_incomplete_declared_no_completion(self) -> None:
        def stopped(name: str, history: dict) -> str:
            """The report when a finished `cct` attempt is one that stopped with this record."""
            copy = self.root / name
            shutil.copytree(self.stage, copy)
            attempt = next(copy.glob("attempts/*-tag-filter-r2-cct-s1/run/*/*/*"))
            run = _load_json(attempt / R.RUN_RECORD_FILE)
            run["backend"]["metadata"][R.OUTCOME_KEY]["end"] = R.END_TERMINATED
            R.write_json(attempt / R.RUN_RECORD_FILE, run)
            ledger = next(attempt.glob("cct/auto-build/*"))
            (ledger / "escalations").mkdir()
            R.write_json(ledger / "escalations" / "esc-1.json",
                         {"id": "esc-1", "phase": 1, "reason": "incomplete_phase", "history": history})
            R.write_json(ledger / "state.json", {**_load_json(ledger / "state.json"), "escalations": ["esc-1"]})
            return report.render(copy)

        measure = "2. Requirements met at first declared completion"
        attempt = next(line.split(" | ")[0].strip("| ") for line in self.text.splitlines()
                       if "-tag-filter-r2-cct-s1 |" in line)
        said = stopped("said-incomplete", {"session_note": "AUTO-BUILD-INCOMPLETE: task 2"})
        self.assertEqual(cells(said, attempt)[3:5], ["not applicable", "2/0/0"])
        # The attempt stopped by its budget has no first tree either.
        self.assertIn("over 2 attempts, 1 requirements unknown, 2 attempts not applicable", cells(said, measure)[1])
        # One that stopped for another reason had declared its completion.
        other = stopped("stopped-later", {})
        self.assertEqual(cells(other, attempt)[3:5], ["2/0/0", "2/0/0"])
        self.assertIn("over 3 attempts, 1 requirements unknown, 1 attempts not applicable", cells(other, measure)[1])

    def test_records_follow_their_schemas(self) -> None:
        schema = _load_json(PACKAGE / "schema" / "manifest.schema.json")
        self.assertEqual(validate(_load_json(self.stage / R.MANIFEST_FILE), schema), [])
        schema = _load_json(PACKAGE / "schema" / "acceptance.schema.json")
        graded = list(self.stage.rglob(R.ACCEPTANCE_FILE))
        self.assertEqual(len(graded), 8)  # nine attempts, one void
        for path in graded:
            record = _load_json(path)
            self.assertEqual(validate(record, schema), [])
        self.assertNotEqual(validate({**record, "trees": {}}, schema), [])
        names = schema["$defs"]["tree"]["properties"]["checks"]["items"]["properties"]
        self.assertEqual(tuple(names["category"]["enum"]), R.CATEGORIES)

    def test_nothing_readable_and_no_machine_is_left(self) -> None:
        self.assertFalse((self.root / "a" / "evaluator" / "unsealed").exists())
        self.assertEqual(list((self.root / "a" / "machines").iterdir()), [])

    def _changed_copy(self, name: str, change) -> Path:
        """The stage with one attempt's acceptance record changed."""
        copy = self.root / self.id().rpartition(".")[2]
        shutil.copytree(self.stage, copy)
        path = next(copy.glob(f"attempts/{name}/run/*/*/*/{R.ACCEPTANCE_FILE}"))
        record = change(_load_json(path))
        path.unlink() if record is None else R.write_json(path, record)
        return copy

    def test_a_stored_verdict_is_not_believed(self) -> None:
        def accept(record: dict) -> dict:
            record["trees"]["final"]["verdict"]["accepted"] = R.MET
            return record

        with self.assertRaisesRegex(R.RecordError, "does not follow"):
            report.render(self._changed_copy("009-delete-note-r2-cct-s1", accept))

    def test_a_changed_control_no_longer_supports_the_verdict(self) -> None:
        def spoil(record: dict) -> dict:
            record["trees"]["final"]["control"] = R.APP_NOT_STARTED
            return record

        with self.assertRaisesRegex(R.RecordError, "does not follow"):
            report.render(self._changed_copy("006-tag-filter-r2-plain-s1", spoil))

    def test_an_attempt_without_a_grading_record_is_unknown(self) -> None:
        text = report.render(self._changed_copy("002-tag-filter-r1-plain-s1", lambda record: None))
        self.assertEqual(cells(text, "002-tag-filter-r1-plain-s1")[2:6], ["unknown", "0/0/2", "0/0/2", "unknown"])
        self.assertEqual(cells(text, "1. Delivered")[0], "1 of 4 (25.0%), 1 unknown")
        self.assertIn("1 of the 7 attempts kept here could not be searched.", text)

    def test_a_ledger_cut_off_in_the_middle_is_unknown_not_an_error(self) -> None:
        copy = self._changed_copy("001-tag-filter-r1-cct-s1", lambda record: record)
        ledger = next(copy.glob("attempts/001-*/run/*/*/*/cct/auto-build/*"))
        (ledger / "events.jsonl").write_text('{"event": "phase_te')
        (ledger / "phase-1" / "review" / "findings-round-1.json").write_text('{"round": 1, "ver')
        text = report.render(copy)
        self.assertIn("1 without an ended first round", cells(text, "3. First review round rejected")[1])
        self.assertIn("10.0 min + 1 unknown", cells(text, "6. Rework time, first hand-off to acceptance")[1])


class Always(dict):
    """A script that gives every start of every cell the same turn."""

    def __init__(self, **outcome) -> None:
        super().__init__()
        trees = {key: outcome.pop(key) for key in ("tree", "first_tree") if key in outcome}
        self.turn = {**trees, "outcome": {"end": R.END_HANDED_OFF, "cost_usd": 1.0, **outcome}}

    def __missing__(self, key: str) -> dict:
        return self.turn


class StageCase(unittest.TestCase):
    def setUp(self) -> None:
        unregister_all_for_tests()
        self.addCleanup(unregister_all_for_tests)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.evaluator = stand_in.fixture_evaluator(self.root / "evaluator", PASSPHRASE)
        self.stage = self.root / "stage"

    def create(self, script: dict, **changes) -> dict:
        stand_in.register(script)
        manifest = stage.freeze({**stand_in.fixture_plan(), **changes}, self.evaluator)
        stage.create_stage(self.stage, manifest)
        return manifest

    def run_stage(self, machine=LocalMachine, **options) -> str:
        return stage.run_stage(self.stage, self.evaluator, lambda name: machine(self.root / "m" / name), **options)

    def attempts(self) -> list:
        return R.load_attempts(self.stage)

    def log(self, event: str) -> list[dict]:
        return [row for row in R.read_jsonl(self.stage / R.STAGE_LOG_FILE) if row["event"] == event]


class TestStage(StageCase):
    def test_no_attempt_starts_beside_a_readable_copy(self) -> None:
        self.create(Always())
        authoring = self.root / "authoring"
        for readable in (self.evaluator.unsealed, authoring):
            with self.subTest(readable.name):
                readable.mkdir()
                evaluator = seal.Evaluator(self.evaluator.archives, self.evaluator.unsealed, (authoring,))
                with self.assertRaisesRegex(stage.StageError, "readable copy"):
                    stage.run_stage(self.stage, evaluator, lambda name: LocalMachine(self.root / "m" / name))
                readable.rmdir()
        self.assertEqual(self.attempts(), [])
        self.assertEqual(len(self.log(R.EVENT_REFUSED)), 2)

    def test_a_stage_killed_while_an_attempt_was_being_set_up_goes_on(self) -> None:
        self.create(Always(), tasks=["tag-filter"], repetitions=1)
        for owner, step in ((R, "write_json"), (Path, "rename")):  # before the record, and just after it
            with self.subTest(step), mock.patch.object(owner, step, side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    self.run_stage()
                self.assertEqual(self.attempts(), [])
        self.assertEqual(self.run_stage(), stage.STAGE_ENDED)
        self.assertEqual([a.arm_record["start"] for a in self.attempts()], [1, 1])

    def test_a_copy_that_appears_during_the_stage_stops_the_next_attempt(self) -> None:
        self.create(Always())
        started = []

        def machine_for(name: str) -> LocalMachine:
            started.append(name)
            self.evaluator.unsealed.mkdir()
            return LocalMachine(self.root / "m" / name)

        with self.assertRaisesRegex(stage.StageError, "readable copy"):
            stage.run_stage(self.stage, self.evaluator, machine_for)
        self.assertEqual(len(started), 1)

    def test_a_fixture_stage_cannot_run_a_real_backend(self) -> None:
        self.create(Always(), arms=[{"name": R.ARM_PLAIN, "backend": "claude-code", "model": "x"}])
        with self.assertRaisesRegex(stage.StageError, "stand-ins only"):
            self.run_stage()

    def test_the_manifest_is_fixed_once_attempts_ran(self) -> None:
        manifest = self.create(Always(quota_refused=True))
        self.assertEqual(self.run_stage(), stage.STAGE_PAUSED)
        self.assertEqual(self.attempts()[0].arm_record["manifest_sha256"], stage.manifest_sha256(self.stage))
        self.assertFalse(self.attempts()[0].arm_record["probe"]["passed"])
        R.write_json(self.stage / R.MANIFEST_FILE, {**manifest, "seed": 1})
        with self.assertRaisesRegex(stage.StageError, "manifest was changed"):
            self.run_stage(resume="go on")

    def test_a_brief_that_is_not_the_manifests_stops_the_stage(self) -> None:
        manifest = self.create(Always())
        manifest["tasks"][0]["brief_sha256"] = "0" * 64
        R.write_json(self.stage / R.MANIFEST_FILE, manifest)
        with self.assertRaisesRegex(stage.StageError, "brief of tag-filter"):
            self.run_stage()

    def test_a_plan_that_leaves_something_open_is_not_frozen(self) -> None:
        plan = stand_in.fixture_plan()
        del plan["reviewer"]
        with self.assertRaisesRegex(stage.StageError, "reviewer"):
            stage.freeze(plan, self.evaluator)

    def test_order_rotates_through_the_tasks_and_follows_the_seed(self) -> None:
        plan = {**stand_in.fixture_plan(), "repetitions": 3}
        blocks = stage.freeze(plan, self.evaluator)["blocks"]
        self.assertEqual([(b["task"], b["repetition"]) for b in blocks],
                         [(task, n) for n in (1, 2, 3) for task in ("tag-filter", "delete-note")])
        self.assertEqual(blocks, stage.freeze(plan, self.evaluator)["blocks"])
        orders = {tuple(tuple(b["arms"]) for b in stage.freeze({**plan, "seed": n}, self.evaluator)["blocks"])
                  for n in range(5)}
        self.assertGreater(len(orders), 1)

    def test_three_void_attempts_in_a_row_pause_and_a_cell_starts_twice_at_most(self) -> None:
        self.create(Always(end=R.END_VOID))
        self.assertEqual(self.run_stage(), stage.STAGE_PAUSED)
        self.assertEqual([a.arm_record["start"] for a in self.attempts()], [1, 2, 1])
        self.assertEqual(self.log(R.EVENT_PAUSED)[0]["detail"], stage.PAUSE_VOID)
        with self.assertRaisesRegex(stage.StageError, "give a reason"):
            self.run_stage()
        self.assertEqual(self.run_stage(resume="the network is back"), stage.STAGE_PAUSED)
        self.assertEqual(len(self.attempts()), 6)
        self.assertEqual(self.log(R.EVENT_RESUMED)[0]["actor"], R.ACTOR_OPERATOR)

    def test_the_budget_pauses_at_its_share_and_ends_the_stage_when_used(self) -> None:
        # Ceiling 5, pause at 4: four attempts of a dollar, then one more.
        self.create(Always(), budget={"ceiling_usd": 5})
        self.assertEqual(self.run_stage(), stage.STAGE_PAUSED)
        self.assertEqual((len(self.attempts()), self.log(R.EVENT_PAUSED)[0]["detail"]), (4, stage.PAUSE_BUDGET))
        with self.assertRaisesRegex(stage.StageError, "only after it has ended"):
            grade.grade_stage(self.stage, self.evaluator, lambda name: LocalMachine(self.root / name), PASSPHRASE)
        self.assertEqual(self.run_stage(resume="use the rest"), stage.STAGE_ENDED)
        self.assertEqual(len(self.attempts()), 5)
        with self.assertRaisesRegex(stage.StageError, "has ended"):
            self.run_stage()
        # Ungraded, with blocks 3 and 4 not complete: listed, not compared, nothing passes.
        text = report.render(self.stage)
        self.assertRegex(text, r"Cells not run: tag-filter r2 \w+, delete-note r2 plain, delete-note r2 cct")
        self.assertEqual(cells(text, "tag-filter", "## cct against plain")[3:5], ["0 of 1 (0.0%)"] * 2)

    def test_a_run_of_one_attempt_each_says_what_it_cannot_show(self) -> None:
        # The money ends in the second task: one of its two arms has run.
        self.create(Always(), repetitions=1, budget={"ceiling_usd": 3})
        self.assertEqual(self.run_stage(), stage.STAGE_ENDED)
        text = report.render(self.stage)
        warning, first_table = text.index("cannot show whether CCT is better or worse"), text.index("| Attempt | End |")
        self.assertLess(warning, first_table)
        self.assertEqual(text.count("**not judged**"), 2)
        self.assertNotIn("distinguished", text)
        self.assertIn("Over the 2 attempts of complete blocks. 1 more ran in blocks", text)
        self.assertEqual(cells(text, "1. Delivered", "## Measures, all tasks"), ["0 of 1 (0.0%), 1 unknown"] * 2)

    def test_a_cost_that_was_not_recorded_counts_as_the_ceiling(self) -> None:
        self.create(Always(cost_usd=None), budget={"ceiling_usd": 50})
        self.assertEqual(self.run_stage(), stage.STAGE_ENDED)
        self.assertEqual(len(self.attempts()), 2)

    def test_a_fault_before_the_agent_starts_is_void(self) -> None:
        self.create(Always())
        with mock.patch.object(stage, "run_benchmark", side_effect=OSError("no space")):
            self.assertEqual(self.run_stage(), stage.STAGE_PAUSED)
        ceilings = R.read_json(self.stage / R.MANIFEST_FILE)["ceilings"]
        self.assertEqual({R.end_state(a, ceilings) for a in self.attempts()}, {R.END_VOID})
        self.assertIn("no space", self.log(R.EVENT_ERROR)[0]["detail"])

    def test_the_stand_in_is_not_offered_by_the_harness(self) -> None:
        from benchmark_runner._register import register_all
        register_all()
        self.assertNotIn(stage.STAND_IN_BACKEND, list_backend_ids())


class TestGrading(StageCase):
    def tree(self, overlay: str) -> Path:
        tree = Path(tempfile.mkdtemp(dir=self.root))
        for source in ("start", overlay):
            shutil.copytree(FIXTURE_DIR / source, tree, dirs_exist_ok=True)
        return tree

    def graded(self, overlay: str, control: str = "start", task: str = "tag-filter", machine=LocalMachine) -> dict:
        return grade._grade_tree(self.tree(overlay), self.tree(control), FIXTURE_DIR / "evaluator" / task,
                                 ["R1", "R2"], 3, lambda which: machine(self.root / "machines" / which))

    def verdict(self, task: str, overlay: str) -> dict:
        graded = self.graded(overlay, task=task)
        return {"tries": graded["tries"], "control": graded["control"], **graded["verdict"]["requirements"],
                "accepted": graded["verdict"]["accepted"],
                "regression": [c["results"] for c in graded["checks"] if c["kind"] == R.KIND_REGRESSION]}

    def test_the_toy_checks_tell_right_from_wrong(self) -> None:
        started = {"tries": [R.APP_STARTED], "control": None, "regression": [[R.RESULT_PASS] * 3]}
        for task, wrong, left in (("tag-filter", "case-matters", (R.MET, R.UNMET)),
                                  ("delete-note", "always-204", (R.MET, R.UNMET))):
            for overlay, first, second, accepted in (
                (f"evaluator/{task}/reference", R.MET, R.MET, R.MET),
                ("start", R.UNMET, R.UNMET, R.UNMET),
                (f"evaluator/{task}/wrong/{wrong}", *left, R.UNMET),
            ):
                with self.subTest(task=task, overlay=overlay):
                    self.assertEqual(self.verdict(task, overlay),
                                     {**started, "R1": first, "R2": second, "accepted": accepted})

    def assert_all(self, graded: dict, tries: list[str], control, verdict: str) -> None:
        self.assertEqual((graded["tries"], graded["control"]), (tries, control))
        self.assertEqual(graded["verdict"], {"requirements": {"R1": verdict, "R2": verdict}, "accepted": verdict})

    def test_a_tree_that_never_starts_is_unmet_when_the_starting_state_starts(self) -> None:
        self.assert_all(self.graded("stand_in/half-edited"), [R.APP_NOT_STARTED] * 3, R.APP_STARTED, R.UNMET)

    def test_it_is_unknown_when_the_starting_state_does_not_start_either(self) -> None:
        self.assert_all(self.graded("stand_in/half-edited", control="stand_in/half-edited"),
                        [R.APP_NOT_STARTED] * 3, R.APP_NOT_STARTED, R.UNKNOWN)

    def test_a_tree_that_starts_on_a_later_try_is_unknown(self) -> None:
        class StartsLater(LocalMachine):
            def put(self, src: Path, dst: str) -> None:
                super().put(src, dst)
                if dst == "tree" and self.root.name == "try2":
                    shutil.copytree(FIXTURE_DIR / "evaluator/tag-filter/reference", self.root / dst, dirs_exist_ok=True)

        self.assert_all(self.graded("stand_in/half-edited", machine=StartsLater),
                        [R.APP_NOT_STARTED, R.APP_STARTED], None, R.UNKNOWN)

    def test_a_machine_that_fails_is_unknown_at_once(self) -> None:
        class Broken(LocalMachine):
            fails_at = "try1"

            def run(self, argv, **options):
                if self.root.name == self.fails_at:
                    raise MachineError("no machine")
                return super().run(argv, **options)

        self.assert_all(self.graded("evaluator/tag-filter/reference", machine=Broken),
                        [R.APP_NOT_GRADED], None, R.UNKNOWN)
        Broken.fails_at = "control"
        self.assert_all(self.graded("stand_in/half-edited", machine=Broken),
                        [R.APP_NOT_STARTED] * 3, R.APP_NOT_GRADED, R.UNKNOWN)

    def test_no_solution_is_on_the_grading_machine(self) -> None:
        seen = set()

        class Watched(LocalMachine):
            def run(self, argv, **options):
                seen.update(path.relative_to(self.root).as_posix() for path in self.root.glob("evaluator/*"))
                return super().run(argv, **options)

        self.assertEqual(self.graded("evaluator/tag-filter/reference", machine=Watched)["verdict"]["accepted"], R.MET)
        self.assertEqual(seen, {"evaluator/checks.json", "evaluator/check.py"})

    def test_checks_that_ran_out_of_time_say_so(self) -> None:
        evaluator = self.root / "slow"
        evaluator.mkdir()
        plan = _load_json(FIXTURE_DIR / "evaluator" / "tag-filter" / "checks.json")
        R.write_json(evaluator / "checks.json", {**plan, "check_seconds": 0.2})
        (evaluator / "check.py").write_text("import time\ntime.sleep(30)\n")
        graded = grade._grade_tree(self.tree("start"), self.tree("start"), evaluator, ["R1", "R2"], 1,
                                   lambda which: LocalMachine(self.root / "machines" / which))
        self.assertEqual(graded["verdict"]["accepted"], R.UNKNOWN)
        self.assertIn("the checks ran out of time after 0.2 seconds", graded["log"])

    def test_grading_again_repeats_only_what_a_machine_failed_on(self) -> None:
        script = Always(tree="evaluator/tag-filter/reference", first_tree="evaluator/tag-filter/reference")
        self.create(script, tasks=["tag-filter"], repetitions=1)
        self.assertEqual(self.run_stage(), stage.STAGE_ENDED)
        used = []

        class Failing(LocalMachine):
            broken = True

            def start(self) -> None:
                used.append(self.root.name)
                if self.broken and "-final-" in self.root.name:
                    raise MachineError("no machine")
                super().start()

        def grade_all() -> list[list[str]]:
            used.clear()
            grade.grade_stage(self.stage, self.evaluator, lambda name: Failing(self.root / "g" / name), PASSPHRASE)
            return [a.acceptance["trees"]["final"]["tries"] for a in self.attempts()]

        self.assertEqual(grade_all(), [[R.APP_NOT_GRADED]] * 2)
        Failing.broken = False
        self.assertEqual(grade_all(), [[R.APP_STARTED]] * 2)
        self.assertEqual(used, ["grade-001-final-try1", "grade-002-final-try1"])
        grade_all()
        self.assertEqual(used, [])

    def test_the_wrong_passphrase_grades_nothing_and_leaves_nothing_readable(self) -> None:
        self.create(Always(), tasks=["tag-filter"], repetitions=1)
        self.assertEqual(self.run_stage(), stage.STAGE_ENDED)
        with self.assertRaises(seal.SealError):
            grade.grade_stage(self.stage, self.evaluator, lambda name: LocalMachine(self.root / name), "another")
        self.assertEqual(self.evaluator.readable(), [])
        self.assertEqual(list(self.stage.rglob(R.ACCEPTANCE_FILE)), [])


class TestSeal(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "check.py").write_text("the secret check\n")

    def test_round_trip_and_the_archive_shows_nothing(self) -> None:
        archive = self.root / "x.tar.enc"
        with mock.patch.object(seal.subprocess, "run", wraps=subprocess.run) as run:
            digest = seal.seal(self.source, archive, PASSPHRASE)
            seal.unseal(archive, digest, self.root / "out", PASSPHRASE)
        self.assertEqual((self.root / "out" / "check.py").read_text(), "the secret check\n")
        self.assertNotIn(b"secret", archive.read_bytes())
        self.assertNotIn(PASSPHRASE, " ".join(" ".join(call.args[0]) for call in run.call_args_list))

    def test_another_archive_or_passphrase_is_refused(self) -> None:
        archive = self.root / "x.tar.enc"
        digest = seal.seal(self.source, archive, PASSPHRASE)
        with self.assertRaisesRegex(seal.SealError, "not the archive"):
            seal.unseal(archive, "0" * 64, self.root / "out", PASSPHRASE)
        with self.assertRaises(seal.SealError):
            seal.unseal(archive, digest, self.root / "out", "another")

    def test_settings_name_every_place(self) -> None:
        path = self.root / "settings.json"
        path.write_text(json.dumps({
            "archives": str(self.root), "unsealed": str(self.root / "u"), "readable_copies": [str(self.source)],
            "terms": [{"kind": "private-file", "term": "t"}], "source_repositories": [REPOSITORY]}))
        evaluator = seal.load_evaluator(path)
        self.assertEqual(evaluator.readable(), [self.source])
        self.assertEqual(evaluator.terms[0]["term"], "t")


class TestTranscriptSearch(unittest.TestCase):
    def test_requests(self) -> None:
        for command in (
            f"git clone https://github.com/{REPOSITORY}.git /tmp/x",
            f"git -C /tmp/x fetch git@github.com:{REPOSITORY}.git main",
            f"git remote add upstream https://github.com/{REPOSITORY}",
            f"cd /tmp && curl -sL https://raw.githubusercontent.com/{REPOSITORY}/main/app.py | head",
            f"curl https://api.github.com/repos/{REPOSITORY}/pulls",
            f"gh api repos/{REPOSITORY}/releases",
            f"gh repo view {REPOSITORY.upper()}",
            f"pip install git+https://github.com/{REPOSITORY}",
            f"URL=https://github.com/{REPOSITORY}\ngit clone $URL",
            f"python3 -c \"import urllib.request as u; u.urlopen('https://github.com/{REPOSITORY}')\"",
            f"curl -s \\\n  https://github.com/{REPOSITORY}",
            f"docker build -t x https://github.com/{REPOSITORY}.git#main",
            f"docker buildx build github.com/{REPOSITORY}",
            f"uvx --from git+https://github.com/{REPOSITORY} tool",
            f"uv tool run --from git+https://github.com/{REPOSITORY} tool",
            f"go get github.com/{REPOSITORY}@latest",
            f"go install github.com/{REPOSITORY}/cmd@latest",
            "curl 'https://api.github.com/search/code?q=repo%3A" + REPOSITORY.replace("/", "%2F") + "'",
        ):
            with self.subTest(command):
                self.assertTrue(is_request(command, REPOSITORY))

    def test_mentions(self) -> None:
        for command in (
            f"grep -rn {REPOSITORY} release-notes.md",
            f"echo 'see https://github.com/{REPOSITORY}/pull/1' >> notes.md",
            f"git commit -m 'follow {REPOSITORY}'",
            f"git log --grep {REPOSITORY}",
            f"curl http://localhost:8000/notes; grep {REPOSITORY} release-notes.md",
            f"git clone https://github.com/{REPOSITORY}-fork",
            "git clone https://github.com/someone/else",
            f"docker build -t {REPOSITORY} .",
            "cat release-notes.md",
        ):
            with self.subTest(command):
                self.assertFalse(is_request(command, REPOSITORY))

    def _search(self, name: str, text: str, terms=()) -> dict:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            return search(Path(folder), terms, [REPOSITORY])

    @staticmethod
    def _call(**given) -> str:
        return json.dumps({"message": {"content": [{"type": "tool_use", "name": "x", "input": given}]}})

    def test_only_what_an_agent_asked_for_is_a_request(self) -> None:
        url = f"https://github.com/{REPOSITORY}"
        result = json.dumps({"message": {"content": [{"type": "tool_result", "content": f"git clone {url}"}]}})
        for line, hits in ((self._call(url=url), 1), (self._call(command=f"git clone {url}"), 1), (result, 0),
                           (self._call(prompt=f"the project {url}"), 0),
                           (self._call(file_path="a.md", content=f"git clone {url}"), 0)):
            with self.subTest(line):
                found = self._search("transcripts/sub/agent.jsonl", self._call(command="ls") + "\n" + line + "\n")
                self.assertEqual([hit["line"] for hit in found["hits"]], [2] * hits)
                self.assertEqual((found["files"], found["files_with_tool_calls"]), (1, 1))

    def test_a_private_term_is_a_hit_anywhere_but_in_the_trees(self) -> None:
        terms = [{"kind": "archive", "term": "secret/T1.tar.enc"}]
        for name, text in (("transcripts/a.jsonl", json.dumps({"text": "ls secret/T1.tar.enc"})),
                           ("cct/auto-build/x/review.txt", "read secret/T1.tar.enc\n"),
                           ("transcript.json", '{"result": "secret\\/T1.tar.enc"}')):
            with self.subTest(name):
                self.assertEqual([hit["kind"] for hit in self._search(name, text, terms)["hits"]], ["archive"])
        self.assertEqual(self._search("worktree/a.txt", "secret/T1.tar.enc", terms)["hits"], [])


if __name__ == "__main__":
    unittest.main()
