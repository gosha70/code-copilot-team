# benchmarks.adapters.saas_delivery.sessions — what Claude Code says of a session.
#
# Reads the messages of ``claude -p``: one JSON object per line with
# ``--output-format stream-json``, one array with ``--output-format json
# --verbose`` (the driver's sessions). Only the documented message types are
# used (code.claude.com/docs/en/agent-sdk/typescript, read on 2026-12-27).
#
# A session that is resumed reports its whole total again, cost and tokens
# (Claude Code 2.1.277 and later), so ``Meter`` takes the earlier part off.

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Optional

from . import records as R

_TOKEN_FIELDS = {"input": "inputTokens", "output": "outputTokens",
                 "cache_read": "cacheReadInputTokens", "cache_write": "cacheCreationInputTokens"}
_TOO_MANY_REQUESTS = 429
# The words of the errors page for a limit that only the owner can lift.
_QUOTA = re.compile(r"credit balance|spend limit|usage limit|hit your .*limit|request rejected \(429\)", re.IGNORECASE)


def read_messages(text: str) -> list[dict]:
    """The messages of one output; a line cut off by a kill is left out."""
    try:
        whole = json.loads(text)
        found = whole if isinstance(whole, list) else [whole]
    except ValueError:
        found = []
        for line in text.splitlines():
            try:
                found.append(json.loads(line))
            except ValueError:
                continue
    return [message for message in found if isinstance(message, dict)]


def last_result(messages: list[dict]) -> Optional[dict]:
    """The run's last result: a run can have several, each with the totals so far."""
    return next((m for m in reversed(messages) if m.get("type") == "result"), None)


def session_id(messages: list[dict]) -> Optional[str]:
    return next((m["session_id"] for m in reversed(messages) if m.get("session_id")), None)


def mcp_servers(messages: list[dict]) -> list[str]:
    return sorted({server["name"] for m in messages if m.get("subtype") == "init"
                   for server in m.get("mcp_servers") or []})


def tools(messages: list[dict]) -> Optional[set[str]]:
    """The tools the session had; None when it did not say."""
    return next((set(m["tools"]) for m in messages if m.get("subtype") == "init" and m.get("tools")), None)


def refused_calls(messages: list[dict]) -> Optional[set[str]]:
    """The tool calls that were refused; None when the session did not come to
    the result that names them."""
    results = [m for m in messages if m.get("type") == "result"]
    if not results:
        return None
    return {call["tool_use_id"] for result in results for call in result.get("permission_denials") or []}


def model_answered(messages: list[dict]) -> bool:
    """Whether a model said anything; Claude Code's own error text does not count."""
    return any(m.get("type") == "assistant" and not m.get("error") for m in messages)


def quota_refused(messages: list[dict]) -> bool:
    """Whether the provider refused for quota or an empty balance (FR-18)."""
    result = last_result(messages) or {}
    return bool(result.get("is_error")) and (
        result.get("api_error_status") == _TOO_MANY_REQUESTS or bool(_QUOTA.search(str(result.get("result")))))


def end_of(messages: list[dict]) -> tuple[str, str]:
    """How a session ended (FR-16), and the words that say so."""
    result = last_result(messages)
    if result is None:
        return (R.END_CRASHED if model_answered(messages) else R.END_VOID), "the session ended without a result"
    detail = str(result.get("result") or "; ".join(map(str, result.get("errors") or [])) or result.get("subtype"))
    if result.get("subtype") == "error_max_budget_usd":
        return R.END_COST_CEILING, detail
    if result.get("stop_reason") == "refusal":
        return R.END_REFUSED, detail
    if result.get("subtype") == "success" and not result.get("is_error"):
        return R.END_HANDED_OFF, detail
    return (R.END_CRASHED if model_answered(messages) else R.END_VOID), detail


@dataclass
class Meter:
    """The usage of an attempt, session by session."""

    rows: list[dict] = field(default_factory=list)
    spent_usd: float = 0.0          # what is known, for the ceiling of the next session
    complete: bool = True           # False once a cost was not recorded
    _totals: dict[str, dict] = field(default_factory=dict)

    @property
    def cost_usd(self) -> Optional[float]:
        return self.spent_usd if self.complete else None

    @property
    def models(self) -> list[str]:
        """The builder's side: every model a session named, sub-agents included."""
        return sorted({row["model"] for row in self.rows if row["model"] and row["role"] != R.ROLE_REVIEW})

    def add_cost(self, usd: Optional[float]) -> None:
        self.spent_usd += usd or 0
        self.complete = self.complete and usd is not None

    def add_session(self, role: str, messages: list[dict], seconds: Optional[float] = None) -> None:
        """One run of ``claude -p``. Its time stands in its first row, so that
        the rows of a session with several models add up to it."""
        results = [m for m in messages if m.get("type") == "result"]
        if seconds is None and results:
            seconds = sum(m.get("duration_ms") or 0 for m in results) / 1000
        result = results[-1] if results else {}
        used = result.get("modelUsage") or {}
        if not used:
            # A crash can report zero for work that was done; that is unknown.
            count = None if model_answered(messages) or not result else 0
            self.add_cost(count)
            self.rows.append({"role": role, "model": None, "seconds": seconds,
                              **dict.fromkeys(R.TOKEN_KINDS, count)})
            return
        total = {"cost": result["total_cost_usd"],
                 "models": {name: {kind: usage.get(key) or 0 for kind, key in _TOKEN_FIELDS.items()}
                            for name, usage in used.items()}}
        nothing: dict = {"cost": 0, "models": {}}
        before = self._totals.get(result["session_id"], nothing)
        if total["cost"] < before["cost"]:  # this version did not carry the totals over
            before = nothing
        self._totals[result["session_id"]] = total
        self.add_cost(total["cost"] - before["cost"])
        spent = {name: {kind: count - before["models"].get(name, {}).get(kind, 0) for kind, count in tokens.items()}
                 for name, tokens in total["models"].items()}
        main, *others = sorted(spent, key=lambda name: -spent[name]["output"])
        self.rows.append({"role": role, "model": main, "seconds": seconds, **spent[main]})
        self.rows += [{"role": role, "model": name, "seconds": 0, **spent[name]}
                      for name in others if any(spent[name].values())]
