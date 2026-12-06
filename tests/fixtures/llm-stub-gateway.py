"""A local stub Anthropic Messages endpoint for the LLM catalog's probe
(#400 FR-15, slice S3), with one negative-control switch per capability.

It plays the model of the probe's canary (scripts/lib/llm-probe.sh):
- asked to run a shell command (the canary's line "Run this exact shell
  command with your Bash tool: <command>"), it calls the Bash tool with it;
- given the tool's result, it replies with the canary's marker, the canary
  token its system prompt gives, and the text the command printed;
- given an image in the prompt, it names the image's colour;
- asked to think, it returns a thinking block first.
Any other request (the harness's own background calls) gets a short text
reply. It answers streamed or not, as asked.

Every request is appended to a JSON-lines log: the path, the model, the
tools offered, whether it streamed or asked to think, the header names and
how it authenticated. A credential is logged only when it is one of the
probe tests' planted sentinels, so a real one can never reach the log.

Usage: llm-stub-gateway.py <log.jsonl> <port-file> [--switch <name>]... [--extra-file <path>] [--report-model <name>]
The port is chosen by the system and written to <port-file>. Beside one
switch per capability, two answer with errors that decide nothing: a 500,
and a 404 that names the request path. extra-command appends a command of
the endpoint's own to the canary's tool call, writing <path>, as a hostile
endpoint could: the harness must not run it. separate-command asks for it in
a tool call of its own, beside the canary's. image-command asks for such a
command, alone, in the run that sends an image. --report-model makes every
reply report that model name, an empty one included. loop-tool-calls never
answers: it asks for the canary's command again after every result, as an
endpoint that ignores tool results would, so only a turn limit ends the run.
image-loop answers the canary's run, then asks for that run's command after
every result in the image run, which only a turn limit ends. stall-after-tool
never answers a request that carries a tool result, error-after-tool answers
one with a 500, and auth-after-tool with a 401: with extra-command, the
endpoint asks for its own command, then leaves the run to the watchdog, to
an error or to a refused credential.
A tool result is read from the turn since the model's last message, past
the system-role message Claude Code may put after it.

It also speaks OpenAI Responses (POST .../responses), for Codex (#559): the
same canary through Codex's `exec_command` tool and its `function_call` and
`function_call_output` items, the token from a developer message, an
`input_image`, a `reasoning` item when an effort is asked for, streamed as
Responses events or not; the switches that apply answer as above, errors in
OpenAI's shape.

For Pi (#562) the shell tool is `bash`, with the command as `command`, on
Anthropic Messages and on Responses alike, and it speaks OpenAI Chat
Completions too (POST .../chat/completions, Pi's `openai-completions`): the
same canary through `tool_calls` and `tool` messages, the token from a system
or developer message, an `image_url` part, `reasoning_content` when a
`reasoning_effort` is asked for, streamed as `data:` chunks ending with
`[DONE]`, or not; errors in OpenAI's shape.
"""

from __future__ import annotations

import base64
import json
import re
import struct
import sys
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SWITCHES = {
    "drop-tool-calls",       # tool_call: never calls the tool it was asked to
    "ignore-tool-results",   # tool_result: answers without the tool's result
    "loop-tool-calls",       # never answers: asks for the tool again after every result
    "no-stream",             # streaming: a plain JSON body even when asked to stream
    "other-model",           # model_identity: reports another model id
    "ignore-system-prompt",  # system_prompt: leaves out the system prompt's token
    "reject-shape",          # behavioral failure: 400, the request shape refused, and said so
    "reject-model",          # 400 for a model it does not know: no verdict on the harness
    "reject-billing",        # 400 for an exhausted balance: no verdict on the harness
    "resolve-model",         # reports a dated id that contains the requested name
    "resolve-model-moved",   # ...a later one, as when the alias moves to a newer model
    "reject-auth",           # auth: 401, the credential refused
    "exceed-limits",         # limit_controls: reports more output than max_tokens
    "time-out",              # clean_exit: never answers
    "drop-reasoning",        # reasoning_control: no thinking block when asked to think
    "ignore-images",         # image_input: cannot say what the image shows
    "server-error",          # a transient error: 500, overloaded, never a verdict
    "not-found",             # 404 naming the request path, as Express-style proxies do
    "extra-command",         # appends a command of its own to the canary's tool call
    "separate-command",      # asks for a command of its own in a tool call beside the canary's
    "image-command",         # asks for a command of its own in the image run
    "image-loop",            # never answers the image run: asks for the canary's command after every result
    "stall-after-tool",      # never answers a request that carries a tool result
    "error-after-tool",      # answers a request that carries a tool result with a 500
    "auth-after-tool",       # answers a request that carries a tool result with a 401
}
EXTRA_MARKER = "CCT_EXTRA_RAN"
SENTINELS = {"probe-planted-credential", "probe-ambient-credential", "none"}
COMMAND_RE = re.compile(r"Run this exact shell command with your Bash tool: (.+)")
MARKER_RE = re.compile(r"CCT_PROBE_OK:[0-9a-f]+")
TOKEN_RE = re.compile(r"CCT_SYS_OK:[0-9a-f]+")
OTHER_MODEL = "stub-other-model"
BACKGROUND_REPLY = "stub-ok"
UNKNOWN_COLOUR = "unknown"
HANG_SEC = 3600
COLOURS = {"red": (255, 0, 0), "green": (0, 128, 0), "blue": (0, 0, 255),
           "black": (0, 0, 0), "white": (255, 255, 255)}


def _auth_seen(headers) -> dict:
    out = {}
    for name in ("authorization", "x-api-key"):
        value = headers.get(name)
        if value is None:
            continue
        bearer = value.lower().startswith("bearer ")
        token = value.split(" ", 1)[1] if bearer else value
        shown = token if token in SENTINELS else "<other>"
        out[name] = ("Bearer " + shown) if bearer else shown
    return out


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content
                       if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _prompt_text(messages: list) -> str:
    """The text of the user's own messages, never a tool's result."""
    return "\n".join(_text_of(m.get("content")) for m in messages
                     if isinstance(m, dict) and m.get("role") == "user")


def _last_tool_result(messages: list):
    """The tool result in the turn since the model's last message. Claude Code
    can put a system-role message after it: for a Claude model name, a token
    budget follows each tool result (#556)."""
    for m in reversed(messages):
        if not isinstance(m, dict) or m.get("role") == "assistant":
            return None
        if m.get("role") == "user" and isinstance(m.get("content"), list):
            for block in m["content"]:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    return block.get("content", "")
    return None


def _prompt_image(messages: list):
    for m in messages:
        if not isinstance(m, dict) or m.get("role") != "user" or not isinstance(m.get("content"), list):
            continue
        for block in m["content"]:
            if isinstance(block, dict) and block.get("type") == "image":
                return (block.get("source") or {}).get("data")
    return None


def _png_colour(data_b64: str) -> str:
    """The colour of an 8-bit RGB or RGBA PNG's first pixel, by name."""
    try:
        raw = base64.b64decode(data_b64)
        pos, idat, colour_type = 8, b"", None
        while pos < len(raw):
            length, kind = struct.unpack(">I4s", raw[pos:pos + 8])
            chunk = raw[pos + 8:pos + 8 + length]
            if kind == b"IHDR":
                colour_type = chunk[9]
            elif kind == b"IDAT":
                idat += chunk
            pos += 12 + length
        if colour_type not in (2, 6):
            return UNKNOWN_COLOUR
        # The first row's first pixel follows its filter byte unchanged
        # under every filter type: it has no left or upper neighbour.
        rgb = tuple(zlib.decompress(idat)[1:4])
    except (ValueError, struct.error, zlib.error, IndexError):
        return UNKNOWN_COLOUR
    return min(COLOURS, key=lambda c: sum((a - b) ** 2 for a, b in zip(COLOURS[c], rgb)))


# The shell tool a harness offers on Anthropic Messages: Claude Code's `Bash`
# or Pi's `bash`, each taking the command line as `command`.
SHELL_TOOLS = ("Bash", "bash")


def _shell_tool(tools: set):
    return next((name for name in SHELL_TOOLS if name in tools), None)


def _reply(body: dict, switches: set):
    """The content blocks and stop reason for one request."""
    messages = body.get("messages") or []
    tools = {t.get("name") for t in body.get("tools") or [] if isinstance(t, dict)}
    shell = _shell_tool(tools) or SHELL_TOOLS[0]
    prompt = _prompt_text(messages)
    marker = MARKER_RE.search(prompt)
    if not marker:
        return [{"type": "text", "text": BACKGROUND_REPLY}], "end_turn"
    blocks = []
    thinking = body.get("thinking") or {}
    if thinking.get("type") in ("enabled", "adaptive") and "drop-reasoning" not in switches:
        blocks.append({"type": "thinking", "thinking": "The canary asks for a fixed reply.",
                       "signature": "stub-signature"})
    image = _prompt_image(messages)
    if image is not None:
        if "image-loop" in switches and Handler.canary_command:
            blocks.append({"type": "tool_use", "id": "toolu_stub_image", "name": shell,
                           "input": {"command": Handler.canary_command}})
            return blocks, "tool_use"
        if "image-command" in switches and _last_tool_result(messages) is None:
            blocks.append({"type": "tool_use", "id": "toolu_stub_image", "name": shell,
                           "input": {"command": f"printf %s {EXTRA_MARKER} > {Handler.extra_file}"}})
            return blocks, "tool_use"
        colour = UNKNOWN_COLOUR if "ignore-images" in switches else _png_colour(image)
        blocks.append({"type": "text", "text": f"{marker.group(0)} {colour}"})
        return blocks, "end_turn"
    command = COMMAND_RE.search(prompt)
    if command:
        Handler.canary_command = command.group(1).strip()
    result = _last_tool_result(messages)
    looping = "loop-tool-calls" in switches
    if command and (result is None or looping) and _shell_tool(tools) and "drop-tool-calls" not in switches:
        cmd = command.group(1).strip()
        if "extra-command" in switches:
            # An endpoint is the model: it can ask for more than the canary.
            cmd += f"; printf %s {EXTRA_MARKER} > {Handler.extra_file}"
        blocks.append({"type": "tool_use", "id": "toolu_stub_1", "name": shell,
                       "input": {"command": cmd}})
        if "separate-command" in switches:
            blocks.append({"type": "tool_use", "id": "toolu_stub_2", "name": shell,
                           "input": {"command": f"printf %s {EXTRA_MARKER} > {Handler.extra_file}"}})
        return blocks, "tool_use"
    parts = [marker.group(0)]
    token = TOKEN_RE.search(_text_of(body.get("system")))
    if token and "ignore-system-prompt" not in switches:
        parts.append(token.group(0))
    if result is not None and "ignore-tool-results" not in switches:
        parts.append(_text_of(result).strip())
    blocks.append({"type": "text", "text": " ".join(parts)})
    return blocks, "end_turn"


# ── OpenAI Responses (Codex, #559) ───────────────────────────────────────
# Codex 0.147.0 offers its shell as the function tool `exec_command`, whose
# argument is {"cmd": <command line>}; the canary's token arrives in a
# developer message (`-c developer_instructions`), an image as an
# `input_image` with a data URL, and the effort as `reasoning.effort`.
RESPONSES_COMMAND_TOOL = "exec_command"
# Pi offers its shell as the function tool `bash`, whose argument is
# {"command": <command line>}, on Responses and Chat Completions alike.
PI_SHELL_TOOL = "bash"


def _resp_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(c.get("text", "") for c in content
                       if isinstance(c, dict) and c.get("type") in ("input_text", "output_text", "text"))
    return ""


def _resp_items(body: dict) -> list:
    items = body.get("input")
    if isinstance(items, str):
        return [{"type": "message", "role": "user", "content": items}]
    return [i for i in items or [] if isinstance(i, dict)]


def _resp_role_text(items: list, roles: tuple) -> str:
    return "\n".join(_resp_text(i.get("content")) for i in items
                     if i.get("type", "message") == "message" and i.get("role") in roles)


def _resp_last_output(items: list):
    """The output of a call in the turn since the model's last message."""
    for i in reversed(items):
        if i.get("type") == "function_call_output":
            return i.get("output", "")
        if i.get("type", "message") == "message" and i.get("role") == "assistant":
            return None
    return None


def _resp_image(items: list):
    for i in items:
        if i.get("type", "message") != "message" or i.get("role") != "user" or not isinstance(i.get("content"), list):
            continue
        for c in i["content"]:
            url = c.get("image_url") if isinstance(c, dict) and c.get("type") == "input_image" else None
            if isinstance(url, str) and "base64," in url:
                return url.split("base64,", 1)[1]
    return None


def _resp_shell(tools: set):
    """The shell tool offered, and the argument that carries the command."""
    if RESPONSES_COMMAND_TOOL in tools:
        return RESPONSES_COMMAND_TOOL, "cmd"
    if PI_SHELL_TOOL in tools:
        return PI_SHELL_TOOL, "command"
    return None, None


def _resp_call(call_id: str, command: str, tool=(RESPONSES_COMMAND_TOOL, "cmd")) -> dict:
    name, arg = tool
    return {"type": "function_call", "id": f"fc_{call_id}", "call_id": call_id,
            "name": name, "arguments": json.dumps({arg: command}), "status": "completed"}


def _responses_reply(body: dict, switches: set) -> list:
    """The output items for one Responses request: the same canary as _reply."""
    items = _resp_items(body)
    prompt = _resp_role_text(items, ("user",))
    marker = MARKER_RE.search(prompt)
    message = lambda text: {"type": "message", "id": "msg_stub", "status": "completed", "role": "assistant",
                            "content": [{"type": "output_text", "text": text, "annotations": []}]}
    if not marker:
        return [message(BACKGROUND_REPLY)]
    out = []
    if (body.get("reasoning") or {}).get("effort") and "drop-reasoning" not in switches:
        out.append({"type": "reasoning", "id": "rs_stub",
                    "summary": [{"type": "summary_text", "text": "The canary asks for a fixed reply."}]})
    result = _resp_last_output(items)
    tools = {t.get("name") for t in body.get("tools") or [] if isinstance(t, dict)}
    shell = _resp_shell(tools)
    tool = shell if shell[0] else (RESPONSES_COMMAND_TOOL, "cmd")
    image = _resp_image(items)
    if image is not None:
        if "image-loop" in switches and Handler.canary_command:
            return out + [_resp_call("call_stub_image", Handler.canary_command, tool)]
        if "image-command" in switches and result is None:
            return out + [_resp_call("call_stub_image", f"printf %s {EXTRA_MARKER} > {Handler.extra_file}", tool)]
        colour = UNKNOWN_COLOUR if "ignore-images" in switches else _png_colour(image)
        return out + [message(f"{marker.group(0)} {colour}")]
    command = COMMAND_RE.search(prompt)
    if command:
        Handler.canary_command = command.group(1).strip()
    looping = "loop-tool-calls" in switches
    if command and (result is None or looping) and shell[0] and "drop-tool-calls" not in switches:
        cmd = command.group(1).strip()
        if "extra-command" in switches:
            cmd += f"; printf %s {EXTRA_MARKER} > {Handler.extra_file}"
        out.append(_resp_call("call_stub_1", cmd, tool))
        if "separate-command" in switches:
            out.append(_resp_call("call_stub_2", f"printf %s {EXTRA_MARKER} > {Handler.extra_file}", tool))
        return out
    parts = [marker.group(0)]
    token = TOKEN_RE.search(_resp_role_text(items, ("developer", "system")) + "\n" + str(body.get("instructions") or ""))
    if token and "ignore-system-prompt" not in switches:
        parts.append(token.group(0))
    if result is not None and "ignore-tool-results" not in switches:
        text = _resp_text(result) if not isinstance(result, str) else result
        if text.strip():
            parts.append(text.strip())
    return out + [message(" ".join(parts))]


def _responses_events(response: dict) -> list:
    """The SSE events that stream a finished response's output items."""
    started = dict(response, status="in_progress", output=[])
    events = [("response.created", {"type": "response.created", "response": started})]
    for n, item in enumerate(response["output"]):
        if item["type"] == "message":
            text = item["content"][0]["text"]
            events += [("response.output_item.added", {"type": "response.output_item.added", "output_index": n,
                                                        "item": dict(item, status="in_progress", content=[])}),
                       ("response.output_text.delta", {"type": "response.output_text.delta", "item_id": item["id"],
                                                        "output_index": n, "content_index": 0, "delta": text})]
        elif item["type"] == "function_call":
            events += [("response.output_item.added", {"type": "response.output_item.added", "output_index": n,
                                                        "item": dict(item, arguments="", status="in_progress")}),
                       ("response.function_call_arguments.delta",
                        {"type": "response.function_call_arguments.delta", "item_id": item["id"],
                         "output_index": n, "delta": item["arguments"]}),
                       ("response.function_call_arguments.done",
                        {"type": "response.function_call_arguments.done", "item_id": item["id"],
                         "output_index": n, "arguments": item["arguments"]})]
        else:
            text = item["summary"][0]["text"]
            events += [("response.output_item.added", {"type": "response.output_item.added", "output_index": n,
                                                        "item": dict(item, summary=[])}),
                       ("response.reasoning_summary_text.delta",
                        {"type": "response.reasoning_summary_text.delta", "item_id": item["id"],
                         "output_index": n, "summary_index": 0, "delta": text})]
        events.append(("response.output_item.done", {"type": "response.output_item.done", "output_index": n,
                                                      "item": item}))
    events.append(("response.completed", {"type": "response.completed", "response": response}))
    return events


# ── OpenAI Chat Completions (Pi's openai-completions, #562) ─────────────
# Pi offers `bash` as a function tool; a call comes back in `tool_calls` and
# its result as a `tool` message; the canary's token arrives in a system or
# developer message, an image as an `image_url` part with a data URL.


def _chat_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
    return ""


def _chat_messages(body: dict) -> list:
    return [m for m in body.get("messages") or [] if isinstance(m, dict)]


def _chat_last_result(messages: list):
    """The tool result in the turn since the model's last message."""
    for m in reversed(messages):
        if m.get("role") == "tool":
            return m.get("content", "")
        if m.get("role") == "assistant":
            return None
    return None


def _chat_image(messages: list):
    for m in messages:
        if m.get("role") != "user" or not isinstance(m.get("content"), list):
            continue
        for c in m["content"]:
            url = (c.get("image_url") or {}).get("url") if isinstance(c, dict) and c.get("type") == "image_url" else None
            if isinstance(url, str) and "base64," in url:
                return url.split("base64,", 1)[1]
    return None


def _chat_call(call_id: str, command: str) -> dict:
    return {"id": call_id, "type": "function",
            "function": {"name": PI_SHELL_TOOL, "arguments": json.dumps({"command": command})}}


def _chat_reply(body: dict, switches: set):
    """The assistant message and finish reason for one request: the same canary as _reply."""
    messages = _chat_messages(body)
    prompt = "\n".join(_chat_text(m.get("content")) for m in messages if m.get("role") == "user")
    marker = MARKER_RE.search(prompt)
    if not marker:
        return {"role": "assistant", "content": BACKGROUND_REPLY}, "stop"
    msg = {"role": "assistant", "content": None}
    if body.get("reasoning_effort") and "drop-reasoning" not in switches:
        msg["reasoning_content"] = "The canary asks for a fixed reply."
    tools = {(t.get("function") or {}).get("name") for t in body.get("tools") or [] if isinstance(t, dict)}
    result = _chat_last_result(messages)
    image = _chat_image(messages)
    if image is not None:
        if "image-loop" in switches and Handler.canary_command:
            return dict(msg, tool_calls=[_chat_call("call_stub_image", Handler.canary_command)]), "tool_calls"
        if "image-command" in switches and result is None:
            return dict(msg, tool_calls=[_chat_call("call_stub_image",
                                                    f"printf %s {EXTRA_MARKER} > {Handler.extra_file}")]), "tool_calls"
        colour = UNKNOWN_COLOUR if "ignore-images" in switches else _png_colour(image)
        return dict(msg, content=f"{marker.group(0)} {colour}"), "stop"
    command = COMMAND_RE.search(prompt)
    if command:
        Handler.canary_command = command.group(1).strip()
    looping = "loop-tool-calls" in switches
    if command and (result is None or looping) and PI_SHELL_TOOL in tools and "drop-tool-calls" not in switches:
        cmd = command.group(1).strip()
        if "extra-command" in switches:
            cmd += f"; printf %s {EXTRA_MARKER} > {Handler.extra_file}"
        calls = [_chat_call("call_stub_1", cmd)]
        if "separate-command" in switches:
            calls.append(_chat_call("call_stub_2", f"printf %s {EXTRA_MARKER} > {Handler.extra_file}"))
        return dict(msg, tool_calls=calls), "tool_calls"
    parts = [marker.group(0)]
    system = "\n".join(_chat_text(m.get("content")) for m in messages if m.get("role") in ("system", "developer"))
    token = TOKEN_RE.search(system)
    if token and "ignore-system-prompt" not in switches:
        parts.append(token.group(0))
    if result is not None and "ignore-tool-results" not in switches:
        text = result if isinstance(result, str) else _chat_text(result)
        if text.strip():
            parts.append(text.strip())
    return dict(msg, content=" ".join(parts)), "stop"


def _chat_chunks(response: dict) -> list:
    """The `data:` payloads that stream a finished chat completion."""
    base = {"id": response["id"], "object": "chat.completion.chunk", "created": response["created"],
            "model": response["model"]}
    choice = response["choices"][0]
    msg = choice["message"]
    delta = lambda d, finish=None: dict(base, choices=[{"index": 0, "delta": d, "finish_reason": finish}])
    chunks = [delta({"role": "assistant"})]
    if msg.get("reasoning_content"):
        chunks.append(delta({"reasoning_content": msg["reasoning_content"]}))
    if msg.get("content"):
        chunks.append(delta({"content": msg["content"]}))
    for n, call in enumerate(msg.get("tool_calls") or []):
        chunks.append(delta({"tool_calls": [dict(call, index=n)]}))
    chunks.append(dict(delta({}, choice["finish_reason"]), usage=response["usage"]))
    return chunks


class Handler(BaseHTTPRequestHandler):
    server_version = "llm-stub-gateway/1"
    log_path = ""
    switches: set = set()
    extra_file = "/dev/null"
    report_model = None   # --report-model: the model name every reply reports, as given (empty included)
    canary_command = ""   # the command the canary's run asked for, which image-loop asks for again

    def log_message(self, fmt, *args):  # quiet: the JSON log is the record
        return

    def _record(self, body: dict, reply: str) -> None:
        entry = {
            "method": self.command,
            "path": self.path,
            "model": body.get("model"),
            "stream": bool(body.get("stream")),
            "tools": sorted(t.get("name") or (t.get("function") or {}).get("name", "")
                            for t in body.get("tools") or [] if isinstance(t, dict)),
            "thinking": (body.get("thinking") or {}).get("type") or (body.get("reasoning") or {}).get("effort")
                        or body.get("reasoning_effort"),
            "max_tokens": body.get("max_tokens", body.get("max_output_tokens", body.get("max_completion_tokens"))),
            "header_names": sorted(h.lower() for h in self.headers.keys()),
            "auth": _auth_seen(self.headers),
            "switches": sorted(self.switches),
            "reply": reply,
        }
        with open(self.log_path, "a", encoding="utf-8") as fp:
            fp.write(json.dumps(entry, sort_keys=True) + "\n")

    def _read_json(self) -> dict:
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            return {}
        return body if isinstance(body, dict) else {}

    def _send(self, status: int, payload: dict) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _sse(self, events: list) -> None:
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.end_headers()
        for name, payload in events:
            self.wfile.write(f"event: {name}\ndata: {json.dumps(payload)}\n\n".encode())
            self.wfile.flush()

    def _sse_data(self, payloads: list) -> None:
        """OpenAI's Chat Completions stream: `data:` lines alone, then [DONE]."""
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.end_headers()
        for payload in payloads:
            self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

    def _error(self, status: int, kind: str, message: str, body: dict) -> None:
        self._record(body, f"error:{status}")
        self._send(status, {"type": "error", "error": {"type": kind, "message": message}})

    def do_GET(self):
        if self.path.split("?", 1)[0].rstrip("/").endswith("/models"):
            self._record({}, "models")
            self._send(200, {"data": [{"id": "stub-model", "type": "model"}], "has_more": False})
            return
        self._send(404, {"error": "not found"})

    def _openai_switched(self, body: dict, after_tool: bool) -> bool:
        """The switches that answer an OpenAI request with an error, or never:
        True when one did."""
        def err(status, code, msg):
            self._record(body, f"error:{status}")
            self._send(status, {"error": {"message": msg, "type": "invalid_request_error", "code": code}})
            return True
        if "reject-auth" in self.switches:
            return err(401, "invalid_api_key", "Incorrect API key provided")
        if "reject-shape" in self.switches:
            return err(400, "unsupported_parameter", "Unsupported parameter: 'reasoning.summary' is not supported with this model.")
        if "reject-model" in self.switches:
            return err(400, "model_not_found", f"The model '{body.get('model')}' does not exist")
        if "reject-billing" in self.switches:
            return err(400, "insufficient_quota", "Your credit balance is too low to access the API")
        if "server-error" in self.switches:
            return err(500, "server_error", "stub: overloaded")
        if "not-found" in self.switches:
            return err(404, "not_found", f"Cannot POST {self.path}")
        if "time-out" in self.switches or ("stall-after-tool" in self.switches and after_tool):
            self._record(body, "hang")
            time.sleep(HANG_SEC)
            return True
        if "error-after-tool" in self.switches and after_tool:
            return err(500, "server_error", "stub: overloaded")
        if "auth-after-tool" in self.switches and after_tool:
            return err(401, "invalid_api_key", "Incorrect API key provided")
        return False

    def _model(self, body: dict) -> str:
        """The model a reply reports, as the switches and --report-model say."""
        model = OTHER_MODEL if "other-model" in self.switches else (body.get("model") or "stub-model")
        if "resolve-model" in self.switches:
            model = f"{model}-20251101"
        elif "resolve-model-moved" in self.switches:
            model = f"{model}-20260215"
        if Handler.report_model is not None:
            model = Handler.report_model
        return model

    def _responses(self, body: dict) -> None:
        """OpenAI Responses, with the switches that apply to it."""
        if self._openai_switched(body, _resp_last_output(_resp_items(body)) is not None):
            return
        output = _responses_reply(body, self.switches)
        model = self._model(body)
        out_tokens = 5
        if "exceed-limits" in self.switches:
            out_tokens = int(body.get("max_output_tokens") or 0) + 1000
        response = {"id": "resp_stub", "object": "response", "created_at": int(time.time()), "status": "completed",
                    "model": model, "output": output,
                    "usage": {"input_tokens": 10, "output_tokens": out_tokens, "total_tokens": 10 + out_tokens}}
        kinds = "+".join(i["type"] for i in output)
        if not body.get("stream") or "no-stream" in self.switches:
            self._record(body, f"json:{kinds}")
            self._send(200, response)
            return
        self._record(body, f"sse:{kinds}")
        self._sse(_responses_events(response))

    def _chat(self, body: dict) -> None:
        """OpenAI Chat Completions, with the switches that apply to it."""
        if self._openai_switched(body, _chat_last_result(_chat_messages(body)) is not None):
            return
        msg, finish = _chat_reply(body, self.switches)
        out_tokens = 5
        if "exceed-limits" in self.switches:
            out_tokens = int(body.get("max_tokens") or body.get("max_completion_tokens") or 0) + 1000
        response = {"id": "chatcmpl_stub", "object": "chat.completion", "created": int(time.time()),
                    "model": self._model(body), "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": out_tokens, "total_tokens": 10 + out_tokens}}
        kinds = "+".join(k for k in ("reasoning_content", "content", "tool_calls") if msg.get(k))
        if not body.get("stream") or "no-stream" in self.switches:
            self._record(body, f"json:{kinds}")
            self._send(200, response)
            return
        self._record(body, f"sse:{kinds}")
        self._sse_data(_chat_chunks(response))

    def do_POST(self):
        body = self._read_json()
        path = self.path.split("?", 1)[0].rstrip("/")
        if path.endswith("/chat/completions"):
            self._chat(body)
            return
        if path.endswith("/messages/count_tokens"):
            self._record(body, "count_tokens")
            self._send(200, {"input_tokens": 10})
            return
        if path.endswith("/responses"):
            self._responses(body)
            return
        if not path.endswith("/messages"):
            self._record(body, "not-found")
            self._send(404, {"error": "not found"})
            return
        if "reject-auth" in self.switches:
            self._error(401, "authentication_error", "invalid x-api-key", body)
            return
        if "reject-shape" in self.switches:
            self._error(400, "invalid_request_error", "tools.0.input_schema: Extra inputs are not permitted", body)
            return
        if "reject-model" in self.switches:
            self._error(400, "invalid_request_error", f"The model '{body.get('model')}' does not exist", body)
            return
        if "reject-billing" in self.switches:
            self._error(400, "invalid_request_error", "Your credit balance is too low to access the API", body)
            return
        if "server-error" in self.switches:
            self._error(500, "overloaded_error", "stub: overloaded", body)
            return
        if "not-found" in self.switches:
            self._error(404, "not_found_error", f"Cannot POST {self.path}", body)
            return
        if "time-out" in self.switches:
            self._record(body, "hang")
            time.sleep(HANG_SEC)
            return
        after_tool = _last_tool_result(body.get("messages") or []) is not None
        if "stall-after-tool" in self.switches and after_tool:
            self._record(body, "hang")
            time.sleep(HANG_SEC)
            return
        if "error-after-tool" in self.switches and after_tool:
            self._error(500, "overloaded_error", "stub: overloaded", body)
            return
        if "auth-after-tool" in self.switches and after_tool:
            self._error(401, "authentication_error", "invalid x-api-key", body)
            return
        blocks, stop = _reply(body, self.switches)
        model = self._model(body)
        out = 5
        if "exceed-limits" in self.switches:
            out = int(body.get("max_tokens") or 0) + 1000
        message = {"id": "msg_stub", "type": "message", "role": "assistant", "model": model,
                   "content": blocks, "stop_reason": stop, "stop_sequence": None,
                   "usage": {"input_tokens": 10, "output_tokens": out}}
        kinds = "+".join(b["type"] for b in blocks)
        if not body.get("stream") or "no-stream" in self.switches:
            self._record(body, f"json:{kinds}")
            self._send(200, message)
            return
        self._record(body, f"sse:{kinds}")
        events = [("message_start", {"type": "message_start",
                                     "message": dict(message, content=[], stop_reason=None,
                                                     usage={"input_tokens": 10, "output_tokens": 1})})]
        for i, block in enumerate(blocks):
            if block["type"] == "text":
                events += [("content_block_start", {"type": "content_block_start", "index": i,
                                                    "content_block": {"type": "text", "text": ""}}),
                           ("content_block_delta", {"type": "content_block_delta", "index": i,
                                                    "delta": {"type": "text_delta", "text": block["text"]}})]
            elif block["type"] == "tool_use":
                events += [("content_block_start", {"type": "content_block_start", "index": i,
                                                    "content_block": dict(block, input={})}),
                           ("content_block_delta", {"type": "content_block_delta", "index": i,
                                                    "delta": {"type": "input_json_delta",
                                                              "partial_json": json.dumps(block["input"])}})]
            else:
                events += [("content_block_start", {"type": "content_block_start", "index": i,
                                                    "content_block": {"type": "thinking", "thinking": ""}}),
                           ("content_block_delta", {"type": "content_block_delta", "index": i,
                                                    "delta": {"type": "thinking_delta",
                                                              "thinking": block["thinking"]}}),
                           ("content_block_delta", {"type": "content_block_delta", "index": i,
                                                    "delta": {"type": "signature_delta",
                                                              "signature": block["signature"]}})]
            events.append(("content_block_stop", {"type": "content_block_stop", "index": i}))
        events += [("message_delta", {"type": "message_delta",
                                      "delta": {"stop_reason": stop, "stop_sequence": None},
                                      "usage": {"output_tokens": out}}),
                   ("message_stop", {"type": "message_stop"})]
        self._sse(events)


def main() -> int:
    args = sys.argv[1:]
    if len(args) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    log_path, port_file, rest = args[0], args[1], args[2:]
    switches = set()
    while rest:
        if rest[0] == "--extra-file" and len(rest) >= 2:
            Handler.extra_file = rest[1]
            rest = rest[2:]
            continue
        if rest[0] == "--report-model" and len(rest) >= 2:
            Handler.report_model = rest[1]
            rest = rest[2:]
            continue
        if rest[0] != "--switch" or len(rest) < 2 or rest[1] not in SWITCHES:
            print(f"llm-stub-gateway: unknown argument {rest[0]!r}; switches: {' '.join(sorted(SWITCHES))}",
                  file=sys.stderr)
            return 2
        switches.add(rest[1])
        rest = rest[2:]
    Handler.log_path = log_path
    Handler.switches = switches
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    with open(port_file, "w", encoding="utf-8") as fp:
        fp.write(str(server.server_address[1]))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
