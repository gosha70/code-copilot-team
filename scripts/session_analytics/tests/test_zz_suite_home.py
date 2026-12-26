"""No test run may touch the developer's own home (``tests/suite_home.py``).

The file name sorts last, so both runners look at the suite's home after every
other test has run.
"""
from __future__ import annotations

import ast
import os
import unittest
from pathlib import Path

# First: the package computes some default paths when it is imported.
from session_analytics.tests.suite_home import DEVELOPER_HOME, SUITE_HOME

from session_analytics import config as cfgmod
from session_analytics import home, setup_cmd

_TESTS = Path(__file__).resolve().parent
_PACKAGE = "session_analytics.tests"


def _imports_the_package(module: ast.Module) -> bool:
    for node in module.body:
        names = [node.module or ""] if isinstance(node, ast.ImportFrom) else (
            [alias.name for alias in node.names] if isinstance(node, ast.Import) else [])
        if any(name == _PACKAGE or name.startswith(_PACKAGE + ".") for name in names):
            return True
    return False


class TheSuiteHasItsOwnHome(unittest.TestCase):
    def test_every_default_path_is_in_the_suites_home(self) -> None:
        self.assertNotEqual(SUITE_HOME, DEVELOPER_HOME)
        self.assertEqual(Path.home(), SUITE_HOME)
        self.assertNotIn(home.ENV_HOME, os.environ)
        self.assertEqual(home.cct_home(), SUITE_HOME / ".cct")
        cfg = cfgmod.load_config()
        self.assertEqual(cfg.dsn, "")  # no saved database, from a .env or the environment
        for path in (cfg.kuzu_path, cfg.harness_stamps_path, str(cfgmod.ENV_FILE),
                     setup_cmd.DEFAULT_DSN.removeprefix("sqlite:///")):  # computed at import
            self.assertTrue(path.startswith(str(SUITE_HOME)), path)

    def test_every_test_module_loads_the_suites_home(self) -> None:
        missing = [
            path.name for path in sorted(_TESTS.glob("test_*.py"))
            if not _imports_the_package(ast.parse(path.read_text(encoding="utf-8")))
        ]
        self.assertEqual(missing, [], f"add `import {_PACKAGE}` before the other imports of the package")

    def test_no_test_wrote_to_the_default_home(self) -> None:
        # A test that needs a store or a graph names its own path. One that
        # lands here would have been the developer's before the suite had its
        # own home.
        written = [p for name in (home.HOME_DEFAULT_REL, home.HOME_LEGACY_REL, cfgmod.ENV_FILE.name)
                   for p in ((SUITE_HOME / name), *(SUITE_HOME / name).rglob("*")) if os.path.lexists(p)]
        self.assertEqual([str(p.relative_to(SUITE_HOME)) for p in written], [])


if __name__ == "__main__":
    unittest.main()
