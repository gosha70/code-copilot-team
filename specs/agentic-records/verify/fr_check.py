#!/usr/bin/env python3
"""Acceptance check for specs/agentic-records: one requirement per FR id.

    python3.11 specs/agentic-records/verify/fr_check.py FR-3 [FR-4 ...]

This is the deterministic verifier behind every entry of
specs/agentic-records/verification.yaml. Admission requires a verifier's
files to exist before the build, so it lives in the spec bundle, where
build sessions may not edit it, and it names the tests the build must
write (fr_map.json) instead of being one of them.

It must fail before the work and pass after: at the commit that
introduces it no mapped test exists, so every FR is red.

An FR is green only when, for every node mapped to it,
  - the test file exists, and a named class is defined in it;
  - pytest exits 0 on the node;
  - at least one test ran, and none was skipped (a skipped check
    verifies nothing). A test that needs something only one machine
    has is deselected in fr_map.json, with the reason, so the check
    gives the same answer on a fresh clone;
and every built-in check mapped to it passes. The built-in checks are
the ones a build session cannot shape: FR-3 and FR-5 compare the built
model.py and protocols.py with the code blocks of the origin issue.

Exit: 0 every requested FR green | 1 any red | 64 usage.
Writes nothing inside the repository.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

VERIFY_DIR = Path(__file__).resolve().parent
REPO = VERIFY_DIR.parents[2]
MAP_FILE = VERIFY_DIR / "fr_map.json"

EXIT_GREEN = 0
EXIT_RED = 1
EXIT_USAGE = 64

NODE_SEP = "::"
JUNIT_COUNTS = ("tests", "failures", "errors", "skipped")


def load_map() -> dict:
    with MAP_FILE.open(encoding="utf-8") as fh:
        return json.load(fh)


# ── pytest nodes ───────────────────────────────────────────────────────


def class_defined(path: Path, class_name: str) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return any(
        isinstance(node, ast.ClassDef) and node.name == class_name
        for node in tree.body
    )


def junit_totals(report: Path) -> dict:
    root = ET.parse(report).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    return {
        key: sum(int(suite.get(key, "0")) for suite in suites)
        for key in JUNIT_COUNTS
    }


def check_node(node: str, runner: dict, deselect: list[str]) -> list[str]:
    """Problems for one pytest node id; empty means green.

    ``deselect`` names tests the requirement does not rest on because they
    need something only one machine has (the map says what and why).
    """
    rel, _, class_name = node.partition(NODE_SEP)
    path = REPO / rel
    if not path.is_file():
        return [f"{node}: test file does not exist"]
    if class_name and not class_defined(path, class_name):
        return [f"{node}: class {class_name} is not defined in {rel}"]

    env = dict(os.environ)
    env.update(runner["env"])
    env["PYTHONPATH"] = os.pathsep.join(
        str(REPO / entry) for entry in runner["pythonpath"]
    )
    with tempfile.TemporaryDirectory(prefix="fr-check-") as tmp:
        report = Path(tmp) / "junit.xml"
        cmd = [
            sys.executable, "-m", "pytest", *runner["pytest_args"],
            *(f"--deselect={name}" for name in deselect),
            f"--junitxml={report}", node,
        ]
        proc = subprocess.run(
            cmd, cwd=REPO, env=env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        tail = "\n".join(proc.stdout.splitlines()[-runner["tail_lines"]:])
        if not report.is_file():
            return [f"{node}: pytest wrote no report (exit {proc.returncode})\n{tail}"]
        totals = junit_totals(report)

    problems = []
    if proc.returncode != 0:
        problems.append(f"{node}: pytest exit {proc.returncode}\n{tail}")
    if totals["failures"] or totals["errors"]:
        problems.append(
            f"{node}: {totals['failures']} failed, {totals['errors']} errored"
        )
    if totals["skipped"]:
        problems.append(
            f"{node}: {totals['skipped']} skipped - a skipped test verifies nothing"
        )
    if totals["tests"] - totals["skipped"] < 1:
        problems.append(f"{node}: no test ran")
    return problems


# ── built-in: the model matches the origin draft ───────────────────────


def origin_model_source(spec: dict) -> str:
    text = (REPO / spec["origin"]).read_text(encoding="utf-8")
    start = text.index(spec["heading"])
    match = re.search(r"```python\n(.*?)\n```", text[start:], re.S)
    if match is None:
        raise ValueError(f"no python block after {spec['heading']!r}")
    return match.group(1)


METHOD = "def"


def describe_module(source: str, filename: str, methods: bool = False) -> tuple[dict, dict]:
    """(classes, assignments) of a module, as normalized source text.

    classes: name -> {"bases", "decorators", "members"}; a member is
    (name, annotation, value) with annotation "" for a plain assignment
    (an enum member) and value "" for a field with no default. With
    ``methods``, a method is a member too: (name, "def", its signature).
    """
    tree = ast.parse(source, filename=filename)
    classes: dict = {}
    assigns: dict = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            members = []
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    members.append((
                        stmt.target.id,
                        ast.unparse(stmt.annotation),
                        ast.unparse(stmt.value) if stmt.value is not None else "",
                    ))
                elif isinstance(stmt, ast.Assign):
                    for target in stmt.targets:
                        if isinstance(target, ast.Name):
                            members.append((target.id, "", ast.unparse(stmt.value)))
                elif methods and isinstance(stmt, ast.FunctionDef):
                    returns = ast.unparse(stmt.returns) if stmt.returns else ""
                    members.append((
                        stmt.name, METHOD, f"({ast.unparse(stmt.args)}) -> {returns}",
                    ))
            classes[node.name] = {
                "bases": [ast.unparse(base) for base in node.bases],
                "decorators": [ast.unparse(dec) for dec in node.decorator_list],
                "members": members,
            }
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assigns[target.id] = ast.unparse(node.value)
    return classes, assigns


def check_origin_parity(spec: dict) -> list[str]:
    """The built module against the origin's code block under a heading.

    Compares every class the origin block defines (bases, decorators,
    members in order) and the named module-level assignments; what the
    built module adds beside them is not compared. A name also listed in
    ``assignments_any_value`` must be assigned, to any value: the origin's
    ``CONTRACT_VERSION`` is the first version, not a value it keeps (FR-2
    checks the version itself).
    """
    built_path = REPO / spec["module"]
    if not built_path.is_file():
        return [f"{spec['module']} does not exist"]
    methods = spec.get("methods", False)
    want_classes, want_assigns = describe_module(
        origin_model_source(spec), spec["origin"], methods
    )
    have_classes, have_assigns = describe_module(
        built_path.read_text(encoding="utf-8"), spec["module"], methods
    )
    for override in spec["deviations"]:
        members = want_classes[override["class"]]["members"]
        for index, (name, _annotation, value) in enumerate(members):
            if name == override["field"]:
                members[index] = (name, override["annotation"], value)
                break
        else:
            raise ValueError(f"deviation names an unknown field: {override}")

    problems = []
    any_value = set(spec.get("assignments_any_value", ()))
    for name in spec["assignments"]:
        if name in any_value:
            if name not in have_assigns:
                problems.append(f"{name}: origin assigns it, {spec['module']} does not")
            continue
        if have_assigns.get(name) != want_assigns[name]:
            problems.append(
                f"{name}: origin has {want_assigns[name]}, "
                f"{spec['module']} has {have_assigns.get(name, '<missing>')}"
            )
    for cls, want in want_classes.items():
        have = have_classes.get(cls)
        if have is None:
            problems.append(f"class {cls} is missing from {spec['module']}")
            continue
        for key in ("bases", "decorators"):
            if have[key] != want[key]:
                problems.append(f"{cls}: {key} {have[key]} != origin {want[key]}")
        if have["members"] != want["members"]:
            want_names = [member[0] for member in want["members"]]
            have_names = [member[0] for member in have["members"]]
            if want_names != have_names:
                problems.append(
                    f"{cls}: members or their order differ - origin {want_names}, "
                    f"built {have_names}"
                )
            else:
                for w, h in zip(want["members"], have["members"]):
                    if w != h:
                        problems.append(
                            f"{cls}.{w[0]}: expected `{w[1]} = {w[2]}`, "
                            f"built has `{h[1]} = {h[2]}` (annotation = default)"
                        )
    return problems


BUILTINS = {
    "origin_model_parity": check_origin_parity,
    "origin_protocols_parity": check_origin_parity,
}


# ── driver ─────────────────────────────────────────────────────────────


def check_fr(fr: str, config: dict) -> list[str]:
    entry = config["requirements"].get(fr)
    if entry is None:
        return [f"{fr} is not in {MAP_FILE.name}"]
    problems: list[str] = []
    for name in entry.get("builtin", []):
        problems += [
            f"{name}: {problem}"
            for problem in BUILTINS[name](config["builtin"][name])
        ]
    deselect = [item["node"] for item in entry.get("deselect", [])]
    for node in entry["nodes"]:
        problems += check_node(node, config["runner"], deselect)
    return problems


def main(argv: list[str]) -> int:
    if not argv or any(not re.fullmatch(r"FR-\d+", arg) for arg in argv):
        sys.stderr.write("usage: fr_check.py FR-N [FR-M ...]\n")
        return EXIT_USAGE
    config = load_map()
    minimum = tuple(config["runner"]["min_python"])
    if sys.version_info[:2] < minimum:
        sys.stderr.write(
            f"fr_check.py needs Python {'.'.join(map(str, minimum))} or newer "
            f"(running {sys.version.split()[0]})\n"
        )
        return EXIT_RED
    red = False
    for fr in argv:
        problems = check_fr(fr, config)
        if problems:
            red = True
            print(f"{fr}: RED")
            for problem in problems:
                print("  - " + problem.replace("\n", "\n    "))
        else:
            print(f"{fr}: green")
    return EXIT_RED if red else EXIT_GREEN


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
