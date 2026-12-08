# session_analytics — copilot session analytics & process-mining pipeline.
#
# Ingests Claude Code (and Aider) session data into PostgreSQL + an
# embedded Kùzu knowledge graph, runs an LLM-as-Judge heuristic pass over
# turns, exposes an MCP server, and serves a Next.js Studio UI.
#
# See specs/session-analytics/spec.md for the feature spec and plan.md for
# the build milestones. Mirrors the structure of ``benchmark_runner``.

import importlib.util as _importlib_util
import sys as _sys
from pathlib import Path as _Path

# agentic_records lives in packages/agentic-records; use it from the checkout unless installed.
_AGENTIC_RECORDS_DIR = _Path(__file__).resolve().parents[2] / "packages" / "agentic-records"
if _importlib_util.find_spec("agentic_records") is None and _AGENTIC_RECORDS_DIR.is_dir():
    _sys.path.append(str(_AGENTIC_RECORDS_DIR))
