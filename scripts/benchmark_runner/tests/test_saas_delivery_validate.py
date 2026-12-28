# The starting project and the validation of a task (saas-delivery-benchmark
# FR-6, FR-8, FR-12) on the toy tasks and on a small stand-in for the public
# project. No model, network or virtual machine.

from __future__ import annotations

import contextlib
import io
import json
import os
import re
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

from benchmark_runner.contracts import TaskSpec  # noqa: E402
from benchmarks.adapters.saas_delivery import __main__ as command  # noqa: E402
from benchmarks.adapters.saas_delivery import fetch, grade, machine, records as R, validate as v  # noqa: E402
from benchmarks.adapters.saas_delivery.adapter import (  # noqa: E402
    FIXTURE_DIR, FIXTURE_TASKS, START_COMMIT_KEY, TASKS_DIR_ENV, SaasDeliveryAdapter)

GIT_ENV = {**os.environ, **{f"GIT_{role}_{key}": "x@example.com" for role in ("AUTHOR", "COMMITTER")
                            for key in ("NAME", "EMAIL")}, "GIT_CONFIG_GLOBAL": os.devnull}
TOY = "tag-filter"


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env=GIT_ENV, capture_output=True, text=True,
                          check=True).stdout.strip()


class FolderCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()


class TestStartingProject(FolderCase):
    def setUp(self) -> None:
        super().setUp()
        source = self.root / "public"
        (source / "app").mkdir(parents=True)
        git("init", "--quiet", cwd=source)
        (source / "app" / "main.py").write_text("print('one')\n")
        (source / ".gitignore").write_text("*.log\n")
        (source / "kept.log").write_text("tracked although ignored\n")
        (source / "good-link").symlink_to("app/main.py")
        (source / "dead-link").symlink_to(".venv/nowhere")
        git("add", "--all", "--force", cwd=source)
        git("commit", "--quiet", "--message", "pinned", cwd=source)
        self.pin = git("rev-parse", "HEAD", cwd=source)
        (source / "app" / "main.py").write_text("print('two')\n")
        git("commit", "--quiet", "--all", "--message", "newer", cwd=source)
        revision = self.root / "REVISION"
        revision.write_text(self.pin + "\n")
        for name, value in (("SOURCE_REPOSITORY", source.as_uri()), ("REVISION_FILE", revision),
                            ("CACHE_ROOT", self.root / "cache")):
            patch = mock.patch.object(fetch, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def workspace(self, name: str) -> Path:
        target = self.root / name
        target.mkdir()
        task = TaskSpec(task_id="T0", language="python", metadata={START_COMMIT_KEY: self.pin})
        SaasDeliveryAdapter().prepare_task(task, target)
        return target

    def test_a_workspace_is_the_pinned_commit_as_one_commit_without_a_remote(self) -> None:
        target = self.workspace("a")
        self.assertEqual((target / "app" / "main.py").read_text(), "print('one')\n")
        self.assertTrue((target / "kept.log").is_file())
        self.assertEqual(git("status", "--short", cwd=target), "")
        self.assertEqual(git("rev-list", "--all", "--count", cwd=target), "1")
        self.assertEqual(git("remote", cwd=target), "")
        # Neither the public commit nor the cache's path is left in it.
        self.assertNotEqual(subprocess.run(["git", "cat-file", "-e", self.pin], cwd=target,
                                           capture_output=True, check=False).returncode, 0)
        for path in (target / ".git").rglob("*"):
            if path.is_file():
                self.assertNotIn(str(self.root).encode(), path.read_bytes(), path)

    def test_every_workspace_is_the_same_commit_whoever_makes_it(self) -> None:
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_NAME": "Operator", "GIT_DIR": "/nowhere"}):
            first = git("rev-parse", "HEAD", cwd=self.workspace("a"))
        second = self.workspace("b")
        self.assertEqual(git("rev-parse", "HEAD", cwd=second), first)
        self.assertNotIn("Operator", git("log", "--format=%an %cn", cwd=second))

    def test_the_runner_can_copy_a_workspace(self) -> None:
        # The runner's snapshot follows links and stops at one that leads nowhere.
        target = self.workspace("a")
        shutil.copytree(target, self.root / "prepared")
        self.assertTrue((target / "good-link").is_symlink())
        self.assertFalse((target / "dead-link").is_symlink())

    def test_the_cache_is_fetched_once(self) -> None:
        self.workspace("a")
        with mock.patch.object(fetch, "SOURCE_REPOSITORY", "file:///nowhere"):
            self.workspace("b")
        self.assertEqual([path.name for path in (self.root / "cache").iterdir()], [self.pin])

    def test_a_cache_that_was_changed_is_noticed(self) -> None:
        cache = fetch.ensure_cached()
        blob = git("rev-parse", f"{self.pin}:app/main.py", cwd=cache)
        other = git("hash-object", "-w", "--no-filters", str(self.root / "REVISION"), cwd=cache)
        path, instead = (cache / "objects" / name[:2] / name[2:] for name in (blob, other))
        path.chmod(0o644)
        shutil.copy(instead, path)
        with self.assertRaises(fetch.FetchError):
            self.workspace("a")

    def test_a_failed_fetch_leaves_no_cache_to_trust(self) -> None:
        with mock.patch.object(fetch, "SOURCE_REPOSITORY", "file:///nowhere"), self.assertRaises(fetch.FetchError):
            fetch.ensure_cached()
        self.assertFalse((self.root / "cache" / self.pin).exists())

    def test_a_task_of_another_commit_is_refused(self) -> None:
        with self.assertRaisesRegex(fetch.FetchError, "pinned commit"):
            fetch.make_workspace(self.root, "0" * 40)

    def test_a_real_tasks_tests_do_not_run_on_this_computer(self) -> None:
        task = TaskSpec(task_id="T0", language="python", metadata={
            START_COMMIT_KEY: self.pin, "test_command": ["touch", "ran"], "test_seconds": 5})
        with self.assertRaisesRegex(NotImplementedError, "inside its machine"):
            SaasDeliveryAdapter().verify(task, self.workspace("a"))


class TestPin(unittest.TestCase):
    def test_the_prepared_machine_caches_the_pinned_commit(self) -> None:
        self.assertRegex(fetch.pinned_revision(), r"^[0-9a-f]{40}$")
        self.assertIn(f"{fetch.SOURCE_REPOSITORY} {fetch.pinned_revision()}\n",
                      machine.TEMPLATE.read_text(encoding="utf-8"))


class TestValidate(FolderCase):
    def setUp(self) -> None:
        super().setUp()
        shutil.copytree(FIXTURE_DIR, self.root / "toy")
        self.files = self.root / "toy" / "evaluator" / TOY
        self.tasks = self.root / "toy" / "tasks"
        self.out = self.root / "out"
        self.machines = []
        patch = mock.patch.dict(os.environ, {TASKS_DIR_ENV: str(self.tasks)})
        patch.start()
        self.addCleanup(patch.stop)

    def validate(self) -> dict:
        def machine_for(name: str) -> machine.LocalMachine:
            self.machines.append(name)
            return machine.LocalMachine(self.root / "machines" / name)

        with contextlib.redirect_stderr(io.StringIO()) as self.printed:
            return v.validate(TOY, self.files.parent, self.out, machine_for)

    def change(self, path: Path, old: str, new: str) -> None:
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new))

    def test_the_toy_tasks_are_valid_by_the_command_a_reader_would_type(self) -> None:
        with mock.patch.dict(os.environ), contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()):
            os.environ.pop(TASKS_DIR_ENV)
            self.assertEqual(command.main(["validate", "--out", str(self.out)]), 0)
        self.assertRegex(out.getvalue(), r"^delete-note: valid, \d+ s\ntag-filter: valid, \d+ s\n$")
        self.assertEqual(sorted(path.name for path in self.out.iterdir()), ["delete-note.json", "tag-filter.json"])

    def test_the_command_fails_on_a_task_that_is_not_valid(self) -> None:
        shutil.rmtree(self.files / "wrong" / "case-matters")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = command.main(["validate", TOY, "--evaluator", str(self.files.parent), "--out", str(self.out)])
        self.assertEqual((code, out.getvalue()),
                         (1, f"{TOY}: NOT valid, 0 s\n  1 wrong solutions, at least 2 are needed\n"))

    def test_the_record_says_which_check_caught_which_solution(self) -> None:
        record = self.validate()
        self.assertTrue(record["valid"])
        self.assertEqual({name: tree["failed"] for name, tree in record["trees"].items()}, {
            "reference": [], "start": ["only-tagged", "any-case"],
            "case-matters": ["any-case"], "needs-a-tag": ["all-without-tag"]})
        self.assertEqual(json.loads((self.out / f"{TOY}.json").read_text()), record)
        self.assertEqual(list((self.root / "machines").iterdir()), [])

    def test_the_record_names_checks_and_nothing_else_about_them(self) -> None:
        self.change(self.files / "checks.json", '"requirement": "R1",', '"requirement": "R1", "looks_for": "a secret",')
        self.change(self.files / "check.py", "import json\n", "import json, sys\nprint('a secret', file=sys.stderr)\n")
        self.validate()
        self.assertNotIn("secret", (self.out / f"{TOY}.json").read_text())

    def assert_defects(self, *expected: str) -> None:
        record = self.validate()
        self.assertEqual((record["valid"], record["defects"]), (False, list(expected)))

    def test_a_check_that_passes_on_the_start_is_a_defect(self) -> None:
        self.change(self.files / "check.py", 'say("any-case", ', 'say("any-case", True or ')
        self.assert_defects("start: any-case passes", "case-matters: no check fails")

    def test_a_regression_check_that_fails_on_the_start_is_a_defect(self) -> None:
        self.change(self.files / "checks.json", '"requirement": "R2", "kind": "new-behaviour"',
                    '"requirement": "R1", "kind": "regression"')
        self.change(self.tasks / TOY / "task.json", '["R1", "R2"]', '["R1"]')
        self.change(self.tasks / TOY / "brief.md", "**R2.**", "**Also.**")
        self.assert_defects("start: any-case fails")

    def test_a_reference_that_fails_is_a_defect(self) -> None:
        self.change(self.files / "reference" / "features.py", '["tag"].lower()', '["tag"]')
        self.assert_defects("reference: any-case fails")

    def test_a_wrong_solution_that_passes_is_a_defect(self) -> None:
        shutil.copy(self.files / "reference" / "features.py", self.files / "wrong" / "case-matters" / "features.py")
        self.assert_defects("case-matters: no check fails")

    def test_runs_that_disagree_are_a_defect(self) -> None:
        self.change(self.files / "check.py", 'say("all-without-tag", ',
                    'from pathlib import Path\nseen = Path("seen")\nfirst = not seen.exists()\nseen.touch()\n'
                    'say("all-without-tag", first and ')
        self.assert_defects(*(f"{name}: all-without-tag is unknown" for name in ("reference", "start", "case-matters")))

    def test_a_check_that_could_not_run_and_an_application_that_did_not_start(self) -> None:
        self.change(self.files / "check.py", 'say("any-case"', '0 or say("another"')
        (self.files / "wrong" / "case-matters" / "features.py").write_text("no python\n")
        record = self.validate()
        self.assertEqual(record["trees"]["case-matters"]["tries"], ["did not start"] * 3)
        self.assertEqual(record["trees"]["case-matters"]["control"], "started")
        self.assertIn("reference: any-case is unknown", record["defects"])
        self.assertIn("case-matters: no check fails", record["defects"])
        self.assertIn("SyntaxError", self.printed.getvalue())

    def test_what_the_files_already_show_is_found_without_a_machine(self) -> None:
        self.change(self.tasks / TOY / "brief.md", "**R2.**", "**Also.**")
        self.change(self.files / "checks.json", '"requirement": "R1"', '"requirement": "R9"')
        shutil.rmtree(self.files / "wrong" / "case-matters")
        self.assert_defects("R2 is not in the brief", "R1 has no new-behaviour check",
                            "check number 1: unknown requirement, kind or category",
                            "1 wrong solutions, at least 2 are needed")
        self.assertEqual(self.machines, [])

    def test_a_requirement_of_the_brief_that_the_task_does_not_list_is_a_defect(self) -> None:
        brief = self.tasks / TOY / "brief.md"
        brief.write_text(brief.read_text() + "\n- R3. Long tags are refused.\n")
        self.assert_defects("R3 is in the brief and not in task.json")
        self.assertEqual(self.machines, [])

    def test_a_tree_that_starts_only_at_a_later_try_is_a_defect(self) -> None:
        real, seen = grade._try, set()

        def late(tree, *args):
            if tree.name in seen or not tree.name.endswith(self.late):
                return real(tree, *args)
            seen.add(tree.name)
            return {"application": R.APP_NOT_STARTED, "log": "", "results": {}}

        for self.late in ("reference", "start", "needs-a-tag"):
            with self.subTest(self.late), mock.patch.object(grade, "_try", late):
                self.assert_defects(f"{self.late}: the application did not start at once (did not start, started)")

    def test_a_validation_that_breaks_off_leaves_no_valid_record(self) -> None:
        path = self.out / f"{TOY}.json"
        signature = {"name": "Owner", "date": "2027-01-01"}
        path.parent.mkdir()
        path.write_text(json.dumps({**self.validate(), "owner_signature": signature}))
        for name, broken in (("grading", mock.patch.object(v, "_grade_tree", side_effect=KeyboardInterrupt)),
                             ("reading", mock.patch.object(v, "_file_defects", side_effect=KeyError))):
            with self.subTest(name), broken, self.assertRaises((KeyboardInterrupt, KeyError)):
                self.validate()
            left = json.loads(path.read_text())
            self.assertEqual((left["valid"], left["defects"]), (False, [v.UNFINISHED]))
        # Nothing of the task changed, so the owner need not read it again.
        again = self.validate()
        self.assertEqual((again["valid"], again["owner_signature"]), (True, signature))
        (self.files / "checks.json").write_text("{")
        with self.assertRaises(ValueError):
            self.validate()
        self.assertFalse(json.loads(path.read_text())["valid"])

    def test_files_that_change_while_they_are_validated_are_a_defect(self) -> None:
        before = self.validate()
        real = v._grade_tree
        for path in (self.tasks / TOY / "brief.md", self.tasks / TOY / "task.json", self.files / "check.py"):
            text = path.read_text()

            def edited(*args):
                path.write_text(text + "\n")
                return real(*args)

            with self.subTest(path.name), mock.patch.object(v, "_grade_tree", edited):
                self.assert_defects("the task's files changed while it was validated")
                left = json.loads((self.out / f"{TOY}.json").read_text())
                self.assertEqual([left[key] for key in v._HASHES], [before[key] for key in v._HASHES])
            path.write_text(text)

    def test_a_name_that_may_not_be_published_is_not_in_the_record(self) -> None:
        self.change(self.tasks / TOY / "task.json", '"start_dir": "../../start"', f'"{START_COMMIT_KEY}": "x"')
        self.change(self.tasks / TOY / "task.json", '"R2"', '"R2 any-case"')
        self.change(self.files / "checks.json", '"only-tagged"', f'"{TOY}-C1"')
        self.change(self.files / "checks.json", '"category": "regression"', '"category": "gives all"')
        os.rename(self.files / "wrong" / "case-matters", self.files / "wrong" / "W1")
        may_not = "has a name that may not be published: number"
        self.assert_defects(f"a requirement {may_not} 2 of 2", f"a check {may_not} 2 of 3", f"a check {may_not} 3 of 3",
                            f"a wrong solution {may_not} 2 of 2", "R2 is in the brief and not in task.json",
                            "check number 2: unknown requirement, kind or category",
                            "check number 3: unknown requirement, kind or category")
        text = (self.out / f"{TOY}.json").read_text()
        for name in ("any-case", "all-without-tag", "gives all", "needs-a-tag"):
            self.assertNotIn(name, text)
        self.assertEqual(self.machines, [])

    def test_a_solution_can_be_a_patch_on_what_it_starts_from(self) -> None:
        wrong = self.files / "wrong" / "case-matters"
        old, new = self.files / "reference" / "features.py", wrong / "features.py"
        diff = subprocess.run(["diff", "-u", "--label", "a/features.py", "--label", "b/features.py", old, new],
                              capture_output=True, text=True, check=False).stdout
        new.unlink()
        (wrong / "solution.patch").write_text("A mistake, explained.\n\n" + diff)
        record = self.validate()
        self.assertEqual((record["valid"], record["trees"]["case-matters"]["failed"]), (True, ["any-case"]))
        (wrong / "solution.patch").write_text(diff.replace("wanted", "missing"))
        with self.assertRaisesRegex(v.ValidationError, "does not apply"):
            self.validate()

    def test_the_application_can_be_started_by_a_script_of_the_evaluator(self) -> None:
        self.change(self.files / "checks.json", '["python3", "-B", "app.py", "{port_file}"]',
                    '["bash", "{evaluator}/start.sh", "{port_file}"]')
        (self.files / "start.sh").write_text('exec python3 -B app.py "$1"\n')
        self.assertTrue(self.validate()["valid"])

    def test_what_a_person_filled_in_stays_until_the_task_changes(self) -> None:
        record = self.validate()
        self.assertIsNone(record["owner_signature"]["name"])
        record["owner_signature"] = {"name": "Owner", "date": "2027-01-01"}
        record["public_overlap"]["overlap"] = "none"
        (self.out / f"{TOY}.json").write_text(json.dumps(record))
        again = self.validate()
        self.assertEqual((again["owner_signature"]["name"], again["public_overlap"]["overlap"]), ("Owner", "none"))
        self.change(self.files / "check.py", "timeout=5", "timeout=6")
        changed = self.validate()
        self.assertEqual((changed["owner_signature"]["name"], changed["public_overlap"]["overlap"]), (None, None))

    def test_a_task_that_does_not_exist(self) -> None:
        with self.assertRaisesRegex(v.ValidationError, "no task T99"):
            v.validate("T99", self.files.parent, self.out, lambda name: None)


if __name__ == "__main__":
    unittest.main()
