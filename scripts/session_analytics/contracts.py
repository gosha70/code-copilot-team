# session_analytics.contracts — ingestion adapter contract surface.
#
# Mirrors benchmark_runner.contracts: frozen dataclasses + a
# runtime_checkable Protocol. The pipeline is copilot-agnostic — any
# copilot (Claude Code, Aider, future Cursor/Codex) implements
# ``SessionAdapter`` to turn its native on-disk format into a uniform
# ``RawSession``. The relational/graph/judge layers downstream never see
# copilot-specific shapes.
#
# Split of responsibility:
#   - the adapter owns "what is a session in this copilot and how do I
#     read it off disk."
#   - the harness owns normalization, persistence, the graph, the judge,
#     and the UI.
#
# All dataclasses are frozen — parsed records must not mutate after
# capture. Null-vs-zero discipline (mirrors BackendResult): ``None`` means
# "the source did not provide this signal"; ``0``/``False`` means "the
# source provided it and it was zero/false." Never coerce one to the other.

from __future__ import annotations

from pathlib import Path
from typing import Optional, Protocol, runtime_checkable

# The legacy session types live in the record contract's transition layer
# (agentic_records.compat, #583) and are re-exported here under their
# existing names so every caller keeps importing them from this module.
from agentic_records.compat import (
    RawHarnessStamp as HarnessStamp,
    RawSession,
    RawToolCall,
    RawTurn,
    SessionRef,
)
from agentic_records.model import Capabilities

__all__ = [
    "HarnessStamp",
    "RawSession",
    "RawToolCall",
    "RawTurn",
    "SessionAdapter",
    "SessionRef",
]


# ── Protocol ───────────────────────────────────────────────────────────


@runtime_checkable
class SessionAdapter(Protocol):
    """Contract every copilot ingestion adapter must satisfy.

    Implementations live under
    ``scripts/session_analytics/adapters/<copilot>.py`` and register via
    ``session_analytics.registry``.
    """

    copilot_id: str

    #: What this source CAN provide (#583, the record contract's
    #: ``Capabilities``). ``turn_identity`` (#371 A6) says whether it
    #: exposes a STABLE PER-TURN IDENTITY that survives a resume, which
    #: is what makes lineage provable rather than inferred. Declared on
    #: the PROTOCOL, with no default, so a new adapter must state it: a
    #: default would silently answer "unsupported" for a source nobody
    #: had considered, and an unknowable rendered as a negative finding
    #: is the exact error FR-14 forbids. A fact the adapter cannot
    #: establish is ``None``, never ``False``.
    capabilities: Capabilities

    def discover(self, root: Optional[Path]) -> list[SessionRef]:
        """Cheaply enumerate sessions under ``root`` (or the configured
        default when ``root`` is ``None``). Must not fully parse."""

    def load(self, ref: SessionRef) -> RawSession:
        """Fully parse the session referenced by ``ref`` into a
        ``RawSession``. Called only after the incremental gate decides
        the session is new or changed."""
