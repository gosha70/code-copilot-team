"""#571 SC-001: the canary corpus and the HTML snapshot.

Without ``--with-text`` no canary is in any snapshot, whatever mode the
store was ingested under, ``none`` included. With it, only what the mode
keeps in a turn's stored preview is. The canaries look like keys, so the
scrub alone would hide a leak: these cases run with it off, and one with it
on. The floor for a project opted out or tightened after ingest is in
``test_canary_floor``, through ``capture_all``.
"""

from __future__ import annotations

import unittest
from unittest import mock

from session_analytics import constants as C
from session_analytics.tests import canary as K
from session_analytics.tests.support import RegistryResetTestCase

_WITH_TEXT = "snapshot session with text"
_PREVIEW_TEXT = {"user_prose", "user_fence", "assistant_fence", "assistant_prose", "preview_straddle"}


def _unscrubbed(dsn: str, session_id: int) -> dict[str, str]:
    with mock.patch("session_analytics.snapshot._clean", lambda value, _secrets: value):
        return K.capture_snapshot(dsn, session_id)


class SnapshotCanaries(K.FamilyCases, RegistryResetTestCase):
    capture = staticmethod(_unscrubbed)
    reaches = {_WITH_TEXT: _PREVIEW_TEXT}

    def test_without_text_no_canary_is_in_a_snapshot_in_any_mode(self) -> None:
        for mode in (C.REDACT_NONE, C.REDACT_CODE, C.REDACT_METADATA_ONLY):
            captured = self.run_family(mode)
            self.assertEqual(len(captured), 5)
            # The pages hold the session, so a leak could show (the noise rule
            # would otherwise drop the corpus, which lives under /tmp).
            self.assertIn("Showing 1 of 1", captured["snapshot sessions"])
            self.assertIn("canaryproj", captured["snapshot sessions"])
            self.assertIn("<dt>Sessions</dt><dd>1</dd>", captured["snapshot benchmark"])
            for path, text in captured.items():
                with self.subTest(mode=mode, path=path):
                    self.assertIn("Snapshot, does not refresh", text)
                    allowed = _PREVIEW_TEXT if path == _WITH_TEXT else set()
                    self.assertEqual(set(K.present(text)) - allowed, set())

    def test_a_project_tightened_after_ingest_leaves_as_markers(self) -> None:
        """``test_canary_floor`` covers this with the scrub on, which would
        hide the leak."""
        for ingested in (C.REDACT_NONE, C.REDACT_CODE):
            dsn = self.sqlite_dsn()
            with K.corpus() as (source, project):
                with K.user_config(K.config_for(project, project_mode=ingested)):
                    sid = K.ingest_corpus(dsn, source)
                with K.user_config(K.config_for(project, project_mode=C.REDACT_METADATA_ONLY)):
                    captured = _unscrubbed(dsn, sid)
            with self.subTest(ingested=ingested):
                self.assertIn("It contains session text", captured[_WITH_TEXT])
                K.assert_no_leak(self, captured, C.REDACT_METADATA_ONLY)


class TheScrubIsTheSecondGuard(K.FamilyCases, RegistryResetTestCase):
    capture = staticmethod(K.capture_snapshot)

    def test_a_key_in_a_preview_does_not_leave_even_with_text(self) -> None:
        text = self.run_family(C.REDACT_NONE)[_WITH_TEXT]
        self.assertIn("It contains session text", text)
        self.assertEqual(K.present(text), [])


if __name__ == "__main__":
    unittest.main()
