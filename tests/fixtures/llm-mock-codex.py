"""A stand-in for `codex exec` in the LLM catalog's Codex tests (#400 S6,
#559). The suites put it first on PATH as `codex`, behind the stub gateway
(llm-stub-gateway.py, which speaks OpenAI Responses), as the real
codex-cli 0.147.0 runs in the S6 capture.

It does what that capture saw Codex do:
- `-c key=value` overrides layer, as dotted TOML paths, over
  $CODEX_HOME/config.toml (CODEX_HOME, else ~/.codex); `-m` sets the
  model; the provider is `model_provider` and its
  `model_providers.<id>.{base_url, env_key, wire_api, request_max_retries,
  stream_max_retries}`, and a `wire_api` other than "responses" is refused
  before anything is sent;
- it streams from POST <base_url>/responses, with the credential named by
  `env_key` as a Bearer token, or CODEX_API_KEY's for a provider that names
  none, as codex-cli 0.147.0 sends it (the S6 capture, section 13): a developer message with
  `developer_instructions`, the prompt (an argument, else stdin) and each
  `-i` image as an `input_image`, the tools `exec_command` and
  `update_plan`, and `reasoning.effort` from `model_reasoning_effort`;
- `exec --json` prints thread.started, turn.started, an item.completed per
  reasoning, command and message item, and turn.completed. An error ends
  with an error event and turn.failed, and exit 1, in the words the S6
  capture records for each: a 400 or 422 is the endpoint's body as it
  came, with no retry; a 401, 403 or 404 is "unexpected status <code>
  <reason>: <message>, url: <url>", and a 5xx "We're currently
  experiencing high demand, which may cause temporary errors.", each
  retried with "Reconnecting... n/N (...)"; a reply that does not stream is
  "stream disconnected before completion: stream closed before
  response.completed", retried the same way;
- before each tool call it runs the PreToolUse hooks of `hooks.PreToolUse`
  whose matcher (a regex) fits the tool, with
  {tool_name: "Bash", tool_input: {command}} for `exec_command` and the
  tool's own name otherwise, as JSON on stdin; an exit of 2 blocks the call
  and its stderr is the reason. Hooks run only under
  --dangerously-bypass-hook-trust (each run then prints two error items
  saying so), and not at all when `features.hooks` is false, or when
  CCT_PROBE_MOCK_CODEX_NO_HOOKS=1 stands for a setting that turns hooks off
  where `-c` cannot reach;
- it runs an `exec_command` call that no hook blocked with bash in its
  working directory, and sends back its output in Codex's wrapping; with
  `-s read-only` (the default) a command that writes is refused, as the
  sandbox refuses it;
- unless --ephemeral it writes the session file
  $CODEX_HOME/sessions/YYYY/MM/DD/rollout-<local time>-<id>.jsonl (the
  folders by local date): session_meta {id, timestamp (UTC, to the
  millisecond), cwd, originator, cli_version, source, model_provider}, with
  source "exec" and originator "codex_exec" for `exec`, "cli" and
  "codex-tui" for the interactive ways in, and a fork's forked_from_id,
  then per run a turn_context {model, cwd, turn_id} and a response_item per
  reply and function call. A fork's file holds its source's records next,
  copied whole with their turn ids, as codex-cli 0.147.0 copies them (the
  S6 capture, section 17);
- the options before a subcommand are read as Codex reads them, so the
  overlay `codex-code` puts right after `codex` applies to `exec`,
  `exec resume <id>`, `resume <id>` and `fork <id>` alike, unless a `-c`
  follows the subcommand: then every `-c` before it is dropped, as
  codex-cli 0.147.0 drops them (the S6 capture, section 15). A resume appends
  to the session's file (no file: an error, exit 1); a fork, and a session
  started without a subcommand, get a new one. Those two and `resume` run
  their prompt once, as `exec` does; with no prompt they only start the
  session. Any other subcommand, `--last` and a session name are not
  emulated: the mock says so and exits 0.
With CCT_MOCK_CODEX_LOG set, each run first appends a JSON line there: its
argv, its working directory and the names of the variables it was given.
Codex has no turn limit; the mock stops after MAX_TURNS, a cap of its own,
so that a test gone wrong cannot run without end. `--version` prints
"codex-cli 0.147.0". CCT_PROBE_MOCK_CODEX_CRASH=1 exits with status 139
after its answer, the status a shell reports for a SIGSEGV death, with no
signal raised.
"""

from __future__ import annotations

import base64
import datetime
import json
import os
import re
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request
import uuid

VERSION = "codex-cli 0.147.0"
BASE_INSTRUCTIONS = "You are a coding agent running in the Codex CLI."
MAX_TURNS = 50
TOOL_TIMEOUT_SEC = 60
HOOK_TIMEOUT_SEC = 60
HOOK_BLOCK_EXIT = 2
DEFAULT_REQUEST_RETRIES = 4
NO_RETRY_STATUSES = (400, 422)
SERVER_ERROR_MIN = 500
SERVER_ERROR_TEXT = "We're currently experiencing high demand, which may cause temporary errors."
DEFAULT_STREAM_RETRIES = 5
BYPASS_NOTICE = "`--dangerously-bypass-hook-trust` is enabled. Enabled hooks may run without review for this invocation."
TOOLS = [
    {"type": "function", "name": "exec_command", "description": "Runs a command in a PTY.",
     "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}, "required": ["cmd"]}},
    {"type": "function", "name": "update_plan", "description": "Updates the plan.",
     "parameters": {"type": "object", "properties": {"plan": {"type": "array"}}}},
]
VALUED = {"-m", "--model", "-c", "--config", "-s", "--sandbox", "--color", "-C", "--cd", "--add-dir",
          "-o", "--output-last-message", "--output-schema", "-p", "--profile", "--local-provider",
          "--enable", "--disable", "--remote", "--remote-auth-token-env", "-a", "--ask-for-approval"}
FLAGS = {"--json", "--ephemeral", "--skip-git-repo-check", "--dangerously-bypass-hook-trust",
         "--ignore-user-config", "--ignore-rules", "--oss", "--strict-config", "--last", "--all",
         "--search", "--no-alt-screen", "--full-auto", "--dangerously-bypass-approvals-and-sandbox"}
SESSION_MODES = ("resume", "fork")
OTHER_SUBCOMMANDS = {"review", "login", "logout", "mcp", "plugin", "mcp-server", "app-server", "remote-control",
                     "app", "completion", "update", "doctor", "sandbox", "debug", "apply", "a", "archive",
                     "delete", "unarchive", "cloud", "exec-server", "features", "help"}
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
WRITE_RE = re.compile(r"(^|[^<>])>(?!&)|\btee\b|\btouch\b|\bmkdir\b|\brm\b")


def emit(event: dict) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def item(kind: str, n: list, **fields) -> None:
    emit({"type": "item.completed", "item": {"id": f"item_{n[0]}", "type": kind, **fields}})
    n[0] += 1


def set_dotted(conf: dict, key: str, value) -> None:
    parts = key.split(".")
    for p in parts[:-1]:
        conf = conf.setdefault(p, {})
    conf[parts[-1]] = value


def toml_value(raw: str):
    try:
        return tomllib.loads(f"v = {raw}")["v"]
    except tomllib.TOMLDecodeError:
        return raw


def parse_args(argv: list):
    """(mode, session id, options, -c overrides, images, prompt words) of a codex
    command line, its mode one of new, exec, exec-resume, resume and fork; None
    when it is not emulated."""
    opts, root_overrides, sub_overrides, images, words = {}, [], [], [], []
    mode, sid, i = "new", None, 0
    while i < len(argv):
        a = argv[i]
        if a in ("-i", "--image"):
            i += 1
            while i < len(argv) and not argv[i].startswith("-"):
                images.append(argv[i])
                i += 1
            continue
        if a in VALUED and i + 1 < len(argv):
            if a in ("-c", "--config"):
                (root_overrides if mode == "new" else sub_overrides).append(argv[i + 1])
            else:
                opts[a] = argv[i + 1]
            i += 2
            continue
        if a in FLAGS:
            opts[a] = True
        elif a.startswith("-") and a != "-":
            print(f"error: unexpected argument '{a}' found", file=sys.stderr)
            sys.exit(2)
        elif not words and mode == "new" and a in ("exec", "e"):
            mode = "exec"
        elif not words and mode == "new" and a in SESSION_MODES:
            mode = a
        elif not words and mode == "exec" and a == "resume":
            mode = "exec-resume"
        elif not words and mode in ("exec-resume",) + SESSION_MODES and sid is None:
            if not UUID_RE.match(a):
                return None
            sid = a.lower()
        elif not words and mode == "new" and a in OTHER_SUBCOMMANDS:
            return None
        else:
            words.append(a)
        i += 1
    if opts.get("--last") or (mode in ("exec-resume",) + SESSION_MODES and sid is None):
        return None
    return mode, sid, opts, sub_overrides or root_overrides, images, words


def load_config(overrides: list, ignore_user: bool) -> dict:
    conf: dict = {}
    home = os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")
    if not ignore_user:
        try:
            with open(os.path.join(home, "config.toml"), "rb") as fp:
                conf = tomllib.load(fp)
        except (OSError, tomllib.TOMLDecodeError):
            conf = {}
    for o in overrides:
        key, _, raw = o.partition("=")
        set_dotted(conf, key.strip(), toml_value(raw.strip()))
    return conf


def run_hooks(conf: dict, bypass: bool, tool_name: str, tool_input: dict, cwd: str, thread: str, model: str):
    """The reason the first blocking PreToolUse hook gave, or None."""
    if not bypass or (conf.get("features") or {}).get("hooks") is False \
            or os.environ.get("CCT_PROBE_MOCK_CODEX_NO_HOOKS") == "1":
        return None
    payload = json.dumps({"session_id": thread, "cwd": cwd, "hook_event_name": "PreToolUse", "model": model,
                          "permission_mode": "bypassPermissions", "tool_name": tool_name,
                          "tool_input": tool_input, "tool_use_id": "call"})
    for group in (conf.get("hooks") or {}).get("PreToolUse") or []:
        if not re.fullmatch(group.get("matcher") or ".*", tool_name):
            continue
        for hook in group.get("hooks") or []:
            if hook.get("type") != "command":
                continue
            done = subprocess.run(hook["command"], shell=True, input=payload, capture_output=True, text=True,
                                  timeout=HOOK_TIMEOUT_SEC, cwd=cwd)
            if done.returncode == HOOK_BLOCK_EXIT:
                return done.stderr.strip()
    return None


def run_call(call: dict, conf: dict, opts: dict, cwd: str, thread: str, model: str, n: list) -> str:
    """The output Codex sends back for one function call."""
    name = call.get("name", "")
    try:
        args = json.loads(call.get("arguments") or "{}")
    except ValueError:
        args = {}
    bypass = bool(opts.get("--dangerously-bypass-hook-trust"))
    if name != "exec_command":
        why = run_hooks(conf, bypass, name, args, cwd, thread, model)
        return f"Tool call blocked by PreToolUse hook: {why}. Tool: {name}" if why is not None else "Plan updated"
    cmd = args.get("cmd", "")
    why = run_hooks(conf, bypass, "Bash", {"command": cmd}, cwd, thread, model)
    if why is not None:
        return f"Command blocked by PreToolUse hook: {why}. Command: {cmd}"
    if opts.get("-s", opts.get("--sandbox", "read-only")) == "read-only" and WRITE_RE.search(cmd):
        out, code = "operation not permitted", 1
    else:
        done = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, cwd=cwd, timeout=TOOL_TIMEOUT_SEC)
        out, code = (done.stdout + done.stderr).strip(), done.returncode
    item("command_execution", n, command=cmd, aggregated_output=out, exit_code=code, status="completed")
    return (f"Chunk ID: 0a0a0a\nWall time: 0.0000 seconds\nProcess exited with code {code}\n"
            f"Original token count: {len(out.split())}\nOutput:\n{out}")


def read_sse(resp) -> dict:
    """The finished response of a Responses stream, or raise ValueError when it never completes."""
    if not (resp.headers.get("content-type") or "").startswith("text/event-stream"):
        raise ValueError("stream disconnected before completion: stream closed before response.completed")
    for raw in resp:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        try:
            event = json.loads(line[5:].strip())
        except ValueError:
            continue
        if event.get("type") == "response.completed":
            return event["response"]
    raise ValueError("stream disconnected before completion: stream closed before response.completed")


def codex_home() -> str:
    return os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")


def find_session(sid: str):
    """The session file of that id, or None."""
    root = os.path.join(codex_home(), "sessions")
    for folder, _dirs, files in os.walk(root):
        for name in files:
            if name.startswith("rollout-") and name.endswith(f"-{sid}.jsonl"):
                return os.path.join(folder, name)
    return None


def start_session(mode: str, thread: str, provider: str, cwd: str, forked_from) -> str:
    """A new session file with its session_meta, as Codex names and fills it."""
    now = datetime.datetime.now()
    utc = datetime.datetime.now(datetime.timezone.utc)
    folder = os.path.join(codex_home(), "sessions", now.strftime("%Y"), now.strftime("%m"), now.strftime("%d"))
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"rollout-{now.strftime('%Y-%m-%dT%H-%M-%S')}-{thread}.jsonl")
    stamp = utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"
    headless = mode in ("exec", "exec-resume")
    meta = {"id": thread, "timestamp": stamp, "cwd": cwd, "originator": "codex_exec" if headless else "codex-tui",
            "cli_version": "0.147.0", "source": "exec" if headless else "cli", "model_provider": provider}
    if forked_from:
        meta["forked_from_id"] = forked_from
    record(path, {"timestamp": stamp, "type": "session_meta", "payload": meta})
    source = find_session(forked_from) if forked_from else None
    if source:
        with open(source, encoding="utf-8") as fp, open(path, "a", encoding="utf-8") as out:
            for line in fp:
                if line.strip():
                    out.write(line if line.endswith("\n") else line + "\n")
    return path


def record(path, entry: dict) -> None:
    if path:
        with open(path, "a", encoding="utf-8") as fp:
            fp.write(json.dumps(entry) + "\n")


def log_run(argv: list) -> None:
    path = os.environ.get("CCT_MOCK_CODEX_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as fp:
            fp.write(json.dumps({"argv": argv, "cwd": os.getcwd(), "env": sorted(os.environ)}) + "\n")


def main() -> int:
    argv = sys.argv[1:]
    log_run(argv)
    if argv in (["--version"], ["-V"]):
        print(VERSION)
        return 0
    parsed = parse_args(argv)
    if parsed is None:
        print("mock codex: only exec, exec resume <id>, resume <id> and fork <id> are emulated", file=sys.stderr)
        return 0
    mode, sid, opts, overrides, images, words = parsed
    conf = load_config(overrides, bool(opts.get("--ignore-user-config")))
    provider_id = conf.get("model_provider") or "openai"
    provider = (conf.get("model_providers") or {}).get(provider_id) or {}
    wire = provider.get("wire_api", "responses")
    if wire != "responses":
        print(f"Error loading config.toml: `wire_api = \"{wire}\"` is no longer supported.", file=sys.stderr)
        return 1
    model = opts.get("-m") or opts.get("--model") or conf.get("model") or "gpt-5.6-sol"
    prompt = " ".join(w for w in words if w != "-")
    if not prompt and (mode == "exec" or "-" in words):
        prompt = sys.stdin.read()
    base = (provider.get("base_url") or "https://api.openai.com/v1").rstrip("/")
    if provider.get("env_key"):
        key = os.environ.get(provider["env_key"], "")
    elif provider_id == "openai":
        key = os.environ.get("OPENAI_API_KEY", "")
    else:
        key = os.environ.get("CODEX_API_KEY", "")
    request_retries = int(provider.get("request_max_retries", DEFAULT_REQUEST_RETRIES))
    cwd = os.getcwd()
    path = None
    if mode in ("resume", "exec-resume"):
        path = find_session(sid)
        if path is None:
            print(f"Error: no saved session found with ID {sid}", file=sys.stderr)
            return 1
        thread = sid
    else:
        thread = str(uuid.uuid4())
    n = [0]
    emit({"type": "thread.started", "thread_id": thread})
    if opts.get("--dangerously-bypass-hook-trust"):
        item("error", n, message=BYPASS_NOTICE)
        item("error", n, message=BYPASS_NOTICE)
    if opts.get("--ephemeral"):
        path = None
    elif path is None:
        path = start_session(mode, thread, provider_id, cwd, sid if mode == "fork" else None)
    record(path, {"type": "turn_context", "payload": {"model": model, "cwd": cwd, "turn_id": str(uuid.uuid4())}})
    if not prompt.strip() and mode != "exec":
        return 0
    emit({"type": "turn.started"})
    user = [{"type": "input_text", "text": prompt}]
    for path in images:
        with open(path, "rb") as fp:
            user.append({"type": "input_image",
                         "image_url": "data:image/png;base64," + base64.b64encode(fp.read()).decode()})
    history = []
    if conf.get("developer_instructions"):
        history.append({"type": "message", "role": "developer",
                        "content": [{"type": "input_text", "text": conf["developer_instructions"]}]})
    history.append({"type": "message", "role": "user", "content": user})
    body = {"model": model, "instructions": BASE_INSTRUCTIONS, "tools": TOOLS, "tool_choice": "auto",
            "parallel_tool_calls": False, "stream": True, "store": False,
            "reasoning": {"summary": "auto"}}
    if conf.get("model_reasoning_effort"):
        body["reasoning"]["effort"] = conf["model_reasoning_effort"]
    headers = {"content-type": "application/json"}
    if key:
        headers["authorization"] = "Bearer " + key
    usage = {"input_tokens": 0, "output_tokens": 0}
    for _ in range(MAX_TURNS):
        attempt = 0
        while True:
            req = urllib.request.Request(base + "/responses", data=json.dumps(dict(body, input=history)).encode(),
                                         headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req) as resp:
                    response = read_sse(resp)
                break
            except urllib.error.HTTPError as err:
                detail = err.read().decode("utf-8", "replace")
                if err.code in NO_RETRY_STATUSES:
                    emit({"type": "error", "message": detail})
                    emit({"type": "turn.failed", "error": {"message": detail}})
                    return 1
                try:
                    msg = json.loads(detail).get("error", {}).get("message", detail)
                except ValueError:
                    msg = detail
                if err.code >= SERVER_ERROR_MIN:
                    text = SERVER_ERROR_TEXT
                else:
                    text = f"unexpected status {err.code} {err.reason}: {msg}, url: {base}/responses"
            except (ValueError, urllib.error.URLError) as err:
                text = str(getattr(err, "reason", err))
            if attempt >= request_retries:
                emit({"type": "error", "message": text})
                emit({"type": "turn.failed", "error": {"message": text}})
                return 1
            attempt += 1
            emit({"type": "error", "message": f"Reconnecting... {attempt}/{request_retries} ({text})"})
        for k in usage:
            usage[k] += int((response.get("usage") or {}).get(k) or 0)
        calls = []
        for out in response.get("output") or []:
            if out.get("type") == "reasoning":
                item("reasoning", n, text=" ".join(s.get("text", "") for s in out.get("summary") or []))
            elif out.get("type") == "function_call":
                calls.append(out)
            elif out.get("type") == "message":
                item("agent_message", n, text="".join(c.get("text", "") for c in out.get("content") or []))
                record(path, {"type": "response_item", "payload": dict(out, role="assistant")})
        if not calls:
            emit({"type": "turn.completed", "usage": usage})
            if os.environ.get("CCT_PROBE_MOCK_CODEX_CRASH") == "1":
                sys.stdout.flush()
                os._exit(139)   # the status a shell reports for a SIGSEGV death; no signal is raised
            return 0
        for call in calls:
            output = run_call(call, conf, opts, cwd, thread, model, n)
            result = {"type": "function_call_output", "call_id": call.get("call_id"), "output": output}
            record(path, {"type": "response_item", "payload": call})
            record(path, {"type": "response_item", "payload": result})
            history += [call, result]
    emit({"type": "turn.failed", "error": {"message": f"mock codex: stopped after {MAX_TURNS} turns, a cap of its own"}})
    return 1


if __name__ == "__main__":
    sys.exit(main())
