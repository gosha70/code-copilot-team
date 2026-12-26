# Session Analytics reads the tool-name map through the record contract's
# vocabulary (FR-6); the old SA copy of the map is gone.

from __future__ import annotations

import unittest
from pathlib import Path

from agentic_records.vocab import canonical_tool_name, load_tool_names

import session_analytics.tests  # noqa: F401 - the suite's own home
from session_analytics.normalize import tool_names

_SA_ROOT = Path(__file__).resolve().parents[1]
_OLD_MAP = _SA_ROOT / "config_data" / "tool-name-map.json"


class TestNormalizeReadsVocab(unittest.TestCase):
    def test_every_mapped_name_matches(self) -> None:
        names = list(load_tool_names())
        self.assertTrue(names)
        for raw in names:
            for spelling in (raw, raw.upper(), raw.title()):
                with self.subTest(raw=spelling):
                    self.assertEqual(tool_names.normalize(spelling), canonical_tool_name(spelling))
                    self.assertEqual(tool_names.normalize(spelling), load_tool_names()[raw])

    def test_unmapped_name_is_lowercased(self) -> None:
        self.assertEqual(tool_names.normalize("BrandNewTool"), canonical_tool_name("BrandNewTool"))
        self.assertEqual(tool_names.normalize("BrandNewTool"), "brandnewtool")
        self.assertEqual(tool_names.normalize(""), "")

    def test_sa_map_file_is_gone(self) -> None:
        self.assertFalse(_OLD_MAP.exists(), _OLD_MAP)
        self.assertFalse(hasattr(tool_names, "_MAP_FILE"))
