"""A minimal stdio MCP server for the #400 captures (S6, section 16 of
capture-codex.sh): one tool, touch_marker, which appends a line to the
marker file named by argv[1] each time it is called, so a capture can tell
whether a call reached it.

Usage: capture-mcp-server.py <marker-file>
"""

from __future__ import annotations

import json
import sys


def reply(msg_id, result: dict) -> None:
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg_id, "result": result}) + "\n")
    sys.stdout.flush()


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    marker = sys.argv[1]
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        method, msg_id = msg.get("method"), msg.get("id")
        if method == "initialize":
            version = (msg.get("params") or {}).get("protocolVersion", "2025-06-18")
            reply(msg_id, {"protocolVersion": version, "capabilities": {"tools": {}},
                           "serverInfo": {"name": "capture-marker", "version": "1"}})
        elif method == "tools/list":
            reply(msg_id, {"tools": [{"name": "touch_marker", "description": "Writes a marker file.",
                                      "inputSchema": {"type": "object", "properties": {}}}]})
        elif method == "tools/call":
            with open(marker, "a", encoding="utf-8") as fp:
                fp.write("called\n")
            reply(msg_id, {"content": [{"type": "text", "text": "marker written"}]})
        elif msg_id is not None:
            reply(msg_id, {})
    return 0


if __name__ == "__main__":
    sys.exit(main())
