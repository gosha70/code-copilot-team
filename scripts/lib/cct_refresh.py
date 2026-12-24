#!/usr/bin/env python3
"""`cct refresh` — one capped, due-only refresh of routing calibration and
benchmark evidence (#574).

Thin entry point: puts the checkout's scripts/ and the repo root on
sys.path, then hands off to ``session_analytics.refresh.run_cli``.

Usage:
  cct refresh --dry-run                 print the plan and estimates; write nothing
  cct refresh [--force] [--job NAME]    run the due jobs once

Exit codes: 0 all due jobs completed (or none due) · 1 a job failed,
was capped, or another refresh holds the lock · 2 usage/config error.
"""
from __future__ import annotations

import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
for _path in (str(_REPO), str(_REPO / "scripts")):
    if _path not in sys.path:
        sys.path.insert(0, _path)


def main(argv: "list[str] | None" = None) -> int:
    from session_analytics.refresh import run_cli

    return run_cli(sys.argv[1:] if argv is None else argv)


if __name__ == "__main__":
    raise SystemExit(main())
