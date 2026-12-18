# Tests that agentic-records is an installable, dependency-free
# distribution (FR-1). The offline install builds a wheel from a temporary
# copy and installs it into a fresh virtual environment (plan D11a); the
# repository itself receives no build output.

from __future__ import annotations

import ast
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import zipfile
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DIR = PKG_ROOT / "agentic_records"
PACKAGE_NAME = "agentic_records"
DIST_NAME = "agentic-records"
BUILD_TOOLS = ("setuptools", "wheel")
SUBPROCESS_TIMEOUT_SECONDS = 600
SCHEMA_FILES = sorted(
    f"{name}.v1.json" for name in (
        "agent_record", "run", "observation", "feedback",
        "evaluation", "log_event", "process_definition",
    )
)

# Runs inside the installed copy: import the package and read every data
# file through importlib.resources, then report what it found.
_PROBE = """
import json
from importlib import resources
import agentic_records
from agentic_records import vocab

root = resources.files("agentic_records")
found = {"vocab": [], "schemas": []}
for section, suffix in (("vocab", ".json"), ("schemas", ".v1.json")):
    for entry in sorted(root.joinpath(section).iterdir(), key=lambda e: e.name):
        if entry.name.endswith(suffix):
            json.loads(entry.read_text(encoding="utf-8"))
            found[section].append(entry.name)
print(json.dumps({
    "contract_version": agentic_records.CONTRACT_VERSION,
    "package_file": agentic_records.__file__,
    "vocab": found["vocab"],
    "schemas": found["schemas"],
    "activities_version": vocab.load_activities()["version"],
    "bash": vocab.canonical_tool_name("Shell"),
}))
"""


def _pyproject() -> dict:
    with (PKG_ROOT / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)


class TestPyproject(unittest.TestCase):
    def test_project_table(self) -> None:
        project = _pyproject()["project"]
        self.assertEqual(project["name"], DIST_NAME)
        self.assertEqual(project["requires-python"], ">=3.11")
        self.assertEqual(project["dependencies"], [])

    def test_version_is_the_contract_version(self) -> None:
        from agentic_records import CONTRACT_VERSION

        self.assertEqual(_pyproject()["project"]["version"], CONTRACT_VERSION)

    def test_data_files_are_declared(self) -> None:
        package_data = _pyproject()["tool"]["setuptools"]["package-data"][PACKAGE_NAME]
        self.assertIn("schemas/*.json", package_data)
        self.assertIn("vocab/*.json", package_data)


class TestStdlibOnly(unittest.TestCase):
    def test_every_import_is_stdlib_or_the_package(self) -> None:
        allowed = set(sys.stdlib_module_names) | {PACKAGE_NAME}
        modules = sorted(PACKAGE_DIR.rglob("*.py"))
        self.assertTrue(modules)
        for path in modules:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    roots = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        continue
                    roots = [(node.module or "").split(".")[0]]
                else:
                    continue
                for root in roots:
                    with self.subTest(module=path.relative_to(PKG_ROOT).as_posix(), imports=root):
                        self.assertIn(root, allowed)


class TestOfflineInstall(unittest.TestCase):
    def _run(self, cmd: list[str], cwd: Path, env: dict) -> str:
        proc = subprocess.run(
            cmd, cwd=cwd, env=env, text=True, timeout=SUBPROCESS_TIMEOUT_SECONDS,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        if proc.returncode != 0:
            self.fail(f"{' '.join(cmd)} exited {proc.returncode}:\n{proc.stdout[-4000:]}")
        return proc.stdout

    def test_wheel_installs_offline_and_reads_its_data(self) -> None:
        missing = [name for name in BUILD_TOOLS if importlib.util.find_spec(name) is None]
        if missing:
            self.fail(
                f"the offline-install test needs {', '.join(missing)} importable in "
                f"{sys.executable} (build tools of this test, not package dependencies): "
                f"run `{sys.executable} -m pip install {' '.join(BUILD_TOOLS)}`"
            )

        tmp = Path(tempfile.mkdtemp(prefix="agentic-records-install-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
        env["PIP_NO_INPUT"] = "1"

        copy = tmp / "src"
        shutil.copytree(
            PKG_ROOT, copy,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "build", "*.egg-info", "tests"),
        )
        wheels = tmp / "wheels"
        self._run(
            [sys.executable, "-m", "pip", "wheel", "--no-index", "--no-deps",
             "--no-build-isolation", "-w", str(wheels), str(copy)],
            tmp, env,
        )
        built = sorted(wheels.glob("*.whl"))
        self.assertEqual(len(built), 1, built)
        # The wheel's description is the package's PyPI page, and a released
        # version's page can never be changed: 0.1.0 shipped without one.
        with zipfile.ZipFile(built[0]) as wheel:
            (metadata,) = [n for n in wheel.namelist() if n.endswith(".dist-info/METADATA")]
            # setuptools writes PKG-INFO in text mode: CRLF on Windows.
            meta = wheel.read(metadata).decode("utf-8").replace("\r\n", "\n")
        self.assertIn("Description-Content-Type: text/markdown", meta)
        self.assertIn((PKG_ROOT / "README.md").read_text(encoding="utf-8").strip(), meta)

        venv = tmp / "venv"
        self._run([sys.executable, "-m", "venv", str(venv)], tmp, env)
        bindir = "Scripts" if os.name == "nt" else "bin"
        python = venv / bindir / ("python.exe" if os.name == "nt" else "python")
        self._run(
            [str(python), "-m", "pip", "install", "--no-index", "--no-deps", str(built[0])],
            tmp, env,
        )

        out = self._run([str(python), "-I", "-B", "-c", _PROBE], tmp, env)
        report = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(report["contract_version"], "0.1.1")
        self.assertTrue(
            Path(report["package_file"]).resolve().is_relative_to(venv.resolve()),
            report["package_file"],
        )
        self.assertEqual(
            report["vocab"], sorted(p.name for p in (PACKAGE_DIR / "vocab").glob("*.json"))
        )
        self.assertIn("tool-names.json", report["vocab"])
        self.assertIn("activities.json", report["vocab"])
        self.assertEqual(report["schemas"], SCHEMA_FILES)
        self.assertEqual(report["activities_version"], "0.1.1")
        self.assertEqual(report["bash"], "bash")


if __name__ == "__main__":
    unittest.main()
