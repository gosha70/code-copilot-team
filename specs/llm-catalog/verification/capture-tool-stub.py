"""A local stub OpenAI Responses endpoint that asks for one tool, for the
#400 captures (S6, section 16 of capture-codex.sh).

Each request's offered tools (the `tools` field and any `additional_tools`
input item, namespaces opened) are appended to a JSON-lines log as
[type, name] pairs. The first request is answered with a call of the tool
STUB_TOOL names, with STUB_INPUT as its input: a custom_tool_call when the
request offers that tool as a custom one, else a function_call, carrying
STUB_NAMESPACE when set. A request that carries a tool's output is answered
with one assistant message. Nothing it logs is a credential.

Usage: capture-tool-stub.py <log.jsonl> <port-file>
"""

from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOOL = os.environ.get("STUB_TOOL", "")
INPUT = os.environ.get("STUB_INPUT", "")
NAMESPACE = os.environ.get("STUB_NAMESPACE", "")
OUTPUT_ITEMS = ("function_call_output", "custom_tool_call_output")


def offered(body: dict) -> list:
    tools = list(body.get("tools") or [])
    for item in body.get("input") or []:
        if isinstance(item, dict) and item.get("type") == "additional_tools":
            tools += list(item.get("tools") or [])
    pairs = []
    for t in tools:
        if not isinstance(t, dict):
            continue
        pairs.append([t.get("type"), t.get("name")])
        if t.get("type") == "namespace":
            pairs += [[f"{t.get('name')}.{u.get('type')}", u.get("name")] for u in t.get("tools") or [] if isinstance(u, dict)]
    return pairs


class Handler(BaseHTTPRequestHandler):
    log_path = ""

    def log_message(self, fmt, *args):  # quiet: the JSON log is the record
        return

    def _sse(self, events: list) -> None:
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.end_headers()
        for name, payload in events:
            self.wfile.write(f"event: {name}\ndata: {json.dumps(payload)}\n\n".encode())
            self.wfile.flush()

    def do_POST(self):
        length = int(self.headers.get("content-length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            body = {}
        pairs = offered(body)
        done = any(isinstance(i, dict) and i.get("type") in OUTPUT_ITEMS for i in body.get("input") or [])
        with open(self.log_path, "a", encoding="utf-8") as fp:
            fp.write(json.dumps({"tools": pairs, "answer": "message" if done else TOOL}) + "\n")
        if done:
            item = {"id": "msg_1", "type": "message", "status": "completed", "role": "assistant",
                    "content": [{"type": "output_text", "text": "stub-done", "annotations": []}]}
        elif any(kind.endswith("custom") and name == TOOL for kind, name in pairs):
            item = {"id": "ctc_1", "type": "custom_tool_call", "status": "completed", "call_id": "call_1",
                    "name": TOOL, "input": INPUT}
        else:
            item = {"id": "fc_1", "type": "function_call", "status": "completed", "call_id": "call_1",
                    "name": TOOL, "arguments": INPUT}
        if NAMESPACE and not done:
            item["namespace"] = NAMESPACE
        resp = {"id": "resp_1", "object": "response", "created_at": 0, "status": "completed",
                "model": body.get("model") or "stub", "output": [item],
                "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}}
        self._sse([
            ("response.created", {"type": "response.created", "response": dict(resp, status="in_progress", output=[])}),
            ("response.output_item.added", {"type": "response.output_item.added", "output_index": 0, "item": item}),
            ("response.output_item.done", {"type": "response.output_item.done", "output_index": 0, "item": item}),
            ("response.completed", {"type": "response.completed", "response": resp}),
        ])


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    Handler.log_path = sys.argv[1]
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    with open(sys.argv[2], "w", encoding="utf-8") as fp:
        fp.write(str(server.server_address[1]))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
