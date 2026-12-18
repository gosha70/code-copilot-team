# The README is the package's PyPI page: its quick start must run as written
# and print what the README says it prints.

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parents[1]
README = PKG_ROOT / "README.md"
QUICK_START = "## Quick start"
TIMEOUT_SECONDS = 120


def _section(text: str, heading: str) -> str:
    start = text.index(heading + "\n")
    following = re.search(r"^## ", text[start + len(heading):], re.M)
    return text[start:start + len(heading) + following.start()] if following else text[start:]


class TestReadmeQuickStart(unittest.TestCase):
    def test_the_quick_start_runs_and_prints_what_the_readme_says(self) -> None:
        section = _section(README.read_text(encoding="utf-8"), QUICK_START)
        (code,) = re.findall(r"^```python\n(.*?)^```", section, re.S | re.M)
        promised = re.search(r"It prints `(.*?)`\s+and `(.*?)`", section, re.S)
        self.assertIsNotNone(promised, "the quick start no longer says what it prints")

        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            env["PYTHONPATH"] = str(PKG_ROOT)
            # Twice in one interpreter, as a re-run notebook cell would run it.
            done = subprocess.run(
                [sys.executable, "-B", "-c", code + "\n" + code], cwd=tmp, env=env,
                capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.splitlines(), [promised.group(1), promised.group(2)] * 2)
            self.assertTrue((Path(tmp) / "events.ocel.json").is_file())


if __name__ == "__main__":
    unittest.main()
