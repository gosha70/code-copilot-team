# Every built-in adapter's session survives the record contract's
# transition layer unchanged: RawSession -> AgentRecord -> RawSession
# (FR-7). Fixtures are the adapters' own; nothing is read from the host.

from __future__ import annotations

import dataclasses
import tempfile
import unittest
from pathlib import Path

from agentic_records.compat import from_raw_session, to_raw_session
from agentic_records.model import Capabilities

from session_analytics import contracts
from session_analytics.adapters.aider import AiderAdapter
from session_analytics.adapters.claude_code import ClaudeCodeAdapter
from session_analytics.adapters.pi import PiAdapter
from session_analytics.tests.support import CLAUDE_CODE_ROOT, FIXTURES
from session_analytics.tests.test_adapter_pi import _rec, _write_project
from session_analytics.tests.test_harness_stamps import DIG_1, FIXTURE_SESSION, SHA_A, _line

_AIDER_ROOT = FIXTURES / "aider"
_CAPS = Capabilities(**{f.name: None for f in dataclasses.fields(Capabilities)})


class TestAdapterRoundTrip(unittest.TestCase):
    def _assert_round_trips(self, adapter, root: Path, expected_sessions: int) -> list:
        refs = adapter.discover(root)
        self.assertEqual(len(refs), expected_sessions)
        sessions = [adapter.load(ref) for ref in refs]
        for raw in sessions:
            with self.subTest(copilot=raw.copilot, session=raw.native_session_id):
                self.assertTrue(raw.turns)
                record = from_raw_session(raw, capabilities=_CAPS)
                self.assertEqual(to_raw_session(record), raw)
        return sessions

    def test_claude_code_fixture(self) -> None:
        sessions = self._assert_round_trips(ClaudeCodeAdapter(harness_stamps_path=""), CLAUDE_CODE_ROOT, 1)
        self.assertTrue(any(t.tool_calls for t in sessions[0].turns))
        self.assertIsNotNone(sessions[0].harness)

    def test_claude_code_fixture_with_a_cct_stamp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ledger = Path(td) / "harness-stamps.jsonl"
            ledger.write_text(_line(FIXTURE_SESSION, "2026-01-01T00:00:00Z", cct_version="1.1.0",
                                    cct_sha=SHA_A, instructions_digest=DIG_1,
                                    providers_digest=DIG_1) + "\n", encoding="utf-8")
            sessions = self._assert_round_trips(ClaudeCodeAdapter(harness_stamps_path=str(ledger)),
                                                CLAUDE_CODE_ROOT, 1)
        self.assertEqual((sessions[0].harness.cct_sha, sessions[0].harness.providers_digest),
                         (SHA_A, DIG_1))

    def test_aider_fixture(self) -> None:
        sessions = self._assert_round_trips(AiderAdapter(), _AIDER_ROOT, 1)
        self.assertEqual(sessions[0].metadata, {"provisional_format": True})

    def test_pi_project(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            _write_project(
                Path(td) / "proj",
                [_rec("w1"), _rec("w2", verification="failed", cost=0.0, at="2026-08-01T00:01:00Z"),
                 _rec("w3", parent="sess-other", cid="corr-2")],
                checkpoint={"featureId": "F-42", "phase": "build"},
            )
            sessions = self._assert_round_trips(PiAdapter(default_root=Path(td)), Path(td), 2)
        self.assertTrue(any(s.phase == "build" for s in sessions))

    def test_contracts_reexports_the_moved_types(self) -> None:
        from agentic_records import compat

        self.assertIs(contracts.SessionRef, compat.SessionRef)
        self.assertIs(contracts.RawToolCall, compat.RawToolCall)
        self.assertIs(contracts.RawTurn, compat.RawTurn)
        self.assertIs(contracts.RawSession, compat.RawSession)
        self.assertIs(contracts.HarnessStamp, compat.RawHarnessStamp)


if __name__ == "__main__":
    unittest.main()
