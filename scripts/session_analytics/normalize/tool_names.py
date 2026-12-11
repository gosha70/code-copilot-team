# session_analytics.normalize.tool_names — canonical tool-id normalization.
#
# The mapping table is DATA owned by the record contract
# (agentic_records/vocab/tool-names.json) and read through
# ``agentic_records.vocab``. ``normalize`` returns the canonical id; the
# caller keeps both the canonical and the raw name (tool_name +
# tool_name_raw columns).

from __future__ import annotations

from agentic_records.vocab import canonical_tool_name


def normalize(name_raw: str) -> str:
    """Map a copilot's raw tool name to a canonical cross-copilot id.

    Unmapped names fall through to their lowercased form so a brand-new
    tool still groups consistently (and surfaces in reports as its own id)
    rather than being dropped.
    """
    return canonical_tool_name(name_raw)
