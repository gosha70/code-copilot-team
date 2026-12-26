"""The suite's own home. The developer's sessions, graph store and settings
live in ``~/.cct``, and their saved database in the checkout's ``.env``; no
test may open them.

Importing ``session_analytics.tests`` runs this once, for both runners, before
a test runs. ``unittest discover`` with the tests directory as its start loads
the test modules as top-level ones and never imports the package by itself, so
every test module imports it (``test_zz_suite_home`` holds that).
"""
from __future__ import annotations

import atexit
import os
import shutil
import site
import tempfile
from pathlib import Path

#: The home of the person running the suite. Only for a test that reads
#: something of theirs on purpose, never anything under ``~/.cct``.
DEVELOPER_HOME = Path.home()

SUITE_HOME = Path(tempfile.mkdtemp(prefix="cct-sa-suite-home-"))
atexit.register(shutil.rmtree, SUITE_HOME, True)

# A child Python finds the packages installed for the user through HOME.
os.environ.setdefault("PYTHONUSERBASE", site.getuserbase())
for _name in [n for n in os.environ if n.startswith("CCT_")]:
    del os.environ[_name]  # CCT_HOME, CCT_SA_DB and the others name real files
os.environ["HOME"] = os.environ["USERPROFILE"] = str(SUITE_HOME)

from session_analytics import config as _config  # noqa: E402 - after the home is set

_config.ENV_FILE = SUITE_HOME / ".env"
