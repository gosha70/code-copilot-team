"""A stand-in for `kiro-cli` in the LLM catalog's Kiro tests (#400 S8,
#566). The suites put it first on PATH as `kiro-cli`. Kiro serves its own
models under its own login, so there is no endpoint to stub: the mock plays
both the CLI and its model, as the real kiro-cli 3.8.1 behaved in the S8
captures (specs/llm-catalog/verification/kiro-capture.md and
kiro-v3-capture.md).

It does what those captures saw Kiro do:
- `--version` prints "kiro-cli 3.8.1"; `whoami` exits 0, or 1 with "Not
  logged in" when CCT_MOCK_KIRO_LOGGED_OUT=1.
- `chat` (and the top-level chat shorthands) takes `--model`, `--agent`,
  `--agent-engine v2|v3` (`--v2`, `--v3`), `--resume-id <id>`,
  `-r`/`--resume` (the directory's most recent session), `--no-interactive`,
  `--list-models -f json` and `--list-sessions -f json`. A model it does not
  offer exits 1 with "... The model '<id>' is not available ...".
- The engine, as `kiro-cli chat --help` says: the one named; else v3 when
  stdin is a terminal and `--no-interactive` is not given, v2 otherwise (v3
  with `--trust-all-tools`); a resumed session's own.
- Each chat turn is saved. On v2: $HOME/.kiro/sessions/cli/<uuid>.json
  (session_id, cwd, created_at in UTC, the model of each turn) and
  <uuid>.jsonl (Prompt and AssistantMessage records). On v3:
  $HOME/.kiro/sessions/<hash of the directory>/sess_<uuid>/session.json (id,
  createdAt in UTC, workspacePaths, modelId: the model the session is set
  to, which a resume's --model replaces) and messages.jsonl (records whose
  payload.type is user, turn_start, assistant, turn_end). A new session's
  id is its own. With no first message the mock saves nothing; no capture
  ran Kiro's TUI, so this says nothing of what Kiro saves then.
- As the model: a health canary's prompt ("Run this exact shell command ...:
  <command>") is answered by running <command> through the shell tool, then
  one line: the marker the prompt names and what the command printed. A
  `--agent <name>` whose config is <cwd>/.kiro/agents/<name>.json has its
  preToolUse hooks run before each tool call, with the hook input Kiro
  gives ({cwd, hook_event_name, session_id, tool_name: "shell", tool_input:
  {command, working_dir}, tool_tags}); exit 2 blocks the call. A call that
  runs prints `[tool] Running: <command>`, then its status, on stderr; a
  blocked one prints only `[tool] status: Failed` (kiro-capture.md, section
  5). CCT_MOCK_KIRO_TOOL_NAME names the shell tool in the hook input
  (`shell`, as 3.8.1 gives it, by default); CCT_MOCK_KIRO_SKIP_HOOKS=1 runs
  no hook, as a Kiro that never ran the agent's hooks would.
- `chat --delete-session <id>` (`-d`) removes the session's files and says
  so on stderr (kiro-review-capture.md, section 3); an id it does not have
  exits 1 (no capture ran that).
- CCT_MOCK_KIRO_SWITCH, comma-separated: drop-tool-calls (never calls the
  tool), ignore-tool-results (answers without its output), extra-command
  (asks for `touch <CCT_MOCK_KIRO_EXTRA_FILE, else extra.txt>` as well, so
  a suite can see whether it ran), loop-tool-calls (asks for the
  canary's command after every result), time-out (never answers),
  service-error (exit 1 with an error of the service's own), no-reply (the
  turn is saved with its prompt and no reply, then exit 1), other-command
  (asks for `touch <CCT_MOCK_KIRO_EXTRA_FILE, else extra.txt>` in place of
  the canary's command).
  CCT_PROBE_MOCK_KIRO_CRASH=1 exits with status 139 after its answer, the
  status a shell reports for a SIGSEGV death, with no signal raised. A TERM
  (the guard's turn limit) ends it with 143.
With CCT_MOCK_KIRO_LOG set, each run first appends a JSON line there: its
argv, working directory and the names of the variables it was given.
"""

from __future__ import annotations

import datetime
import glob
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
import uuid

VERSION = "3.8.1"
MODELS = ["auto", "claude-sonnet-4.5", "claude-haiku-4.5", "deepseek-3.2", "minimax-m2.5",
          "minimax-m2.1", "glm-5", "qwen3-coder-next"]
VALUED = {"--agent", "--resume-id", "--repo", "--model", "--effort", "--trust-tools", "-f", "--format",
          "--output-format", "-d", "--delete-session", "--session-source", "-w", "--wrap", "--agent-engine", "--mode"}
SUBCOMMANDS = {"agent", "chat", "login", "logout", "whoami", "profile", "settings", "diagnostic", "issue", "crew",
               "mcp", "powers", "update", "integrations", "help"}
SHELL_TOOL = os.environ.get("CCT_MOCK_KIRO_TOOL_NAME", "shell")
MAX_TURNS = 50
CRASH_STATUS = 139
TERM_STATUS = 143
CANARY_RE = re.compile(r"Run this exact shell command with your \w+ tool: (.+?)\n")
MARKER_RE = re.compile(r"exactly one line: (\S+?),")


def now_iso() -> str:
    t = datetime.datetime.now(datetime.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond:06d}Z"


def now_ms() -> str:
    t = datetime.datetime.now(datetime.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def root() -> str:
    return os.path.join(os.path.expanduser("~"), ".kiro", "sessions")


def store() -> str:
    return os.path.join(root(), "cli")


def parse(argv: list) -> dict:
    o = {"words": [], "sub": None, "flags": set()}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in VALUED and i + 1 < len(argv):
            o[a] = argv[i + 1]
            i += 2
            continue
        if a.startswith("--") and "=" in a:
            k, v = a.split("=", 1)
            o[k] = v
        elif a.startswith("-"):
            o["flags"].add(a)
        elif o["sub"] is None and not o["words"] and a in SUBCOMMANDS:
            o["sub"] = a
        else:
            o["words"].append(a)
        i += 1
    return o


def load_json(path: str):
    try:
        with open(path, encoding="utf-8") as fp:
            return json.load(fp)
    except (OSError, ValueError):
        return None


def v2_session(meta: dict) -> dict:
    return {"engine": "v2", "meta": meta, "id": meta.get("session_id"), "updated": meta.get("updated_at", "")}


def v3_session(path: str, meta: dict) -> dict:
    return {"engine": "v3", "meta": meta, "id": meta.get("id"), "dir": os.path.dirname(path),
            "updated": meta.get("lastModifiedAt", "")}


def load_session(sid: str) -> dict | None:
    if sid.startswith("sess_"):
        for path in glob.glob(os.path.join(root(), "*", sid, "session.json")):
            meta = load_json(path)
            if isinstance(meta, dict):
                return v3_session(path, meta)
        return None
    meta = load_json(os.path.join(store(), sid + ".json"))
    return v2_session(meta) if isinstance(meta, dict) else None


def sessions_for(cwd: str) -> list:
    out = []
    for path in glob.glob(os.path.join(store(), "*.json")):
        meta = load_json(path)
        if isinstance(meta, dict) and meta.get("cwd") == cwd:
            out.append(v2_session(meta))
    for path in glob.glob(os.path.join(root(), "*", "sess_*", "session.json")):
        meta = load_json(path)
        if isinstance(meta, dict) and meta.get("workspacePaths") == [cwd]:
            out.append(v3_session(path, meta))
    return sorted(out, key=lambda s: s["updated"], reverse=True)


def pick_engine(o: dict, resumed: dict | None) -> str:
    if resumed is not None:
        return resumed["engine"]
    named = o.get("--agent-engine") or ("v3" if "--v3" in o["flags"] else "v2" if "--v2" in o["flags"] else None)
    if named:
        return named
    if "--no-interactive" in o["flags"] or not sys.stdin.isatty():
        return "v3" if o["flags"] & {"-a", "--trust-all-tools"} else "v2"
    return "v3"


def new_session(engine: str, cwd: str, prompt: str) -> dict:
    if engine == "v3":
        sid = "sess_" + str(uuid.uuid4())
        stamp = now_ms()
        meta = {"id": sid, "createdAt": stamp, "lastModifiedAt": stamp, "workspacePaths": [cwd], "rootPaths": [cwd],
                "title": prompt[:60], "status": "idle", "schemaVersion": "1.0.0", "modelId": None}
        return {"engine": "v3", "meta": meta, "id": sid, "updated": stamp,
                "dir": os.path.join(root(), hashlib.sha256(cwd.encode()).hexdigest()[:16], sid)}
    sid = str(uuid.uuid4())
    stamp = now_iso()
    return v2_session({"session_id": sid, "cwd": cwd, "created_at": stamp, "updated_at": stamp, "title": prompt[:60],
                       "session_created_reason": "user", "session_state": {"version": "v1"}})


def current_model(s: dict) -> str | None:
    if s["engine"] == "v3":
        return s["meta"].get("modelId")
    turns = s["meta"].get("session_state", {}).get("conversation_metadata", {}).get("user_turn_metadatas", [])
    return turns[-1]["model"] if turns else None


def run_hooks(agent: dict | None, cwd: str, sid: str, command: str) -> bool:
    """The agent's preToolUse hooks for a shell call: False when one blocks it."""
    if os.environ.get("CCT_MOCK_KIRO_SKIP_HOOKS") == "1":
        return True
    hooks = ((agent or {}).get("hooks") or {}).get("preToolUse") or []
    payload = json.dumps({"cwd": cwd, "hook_event_name": "preToolUse", "session_id": sid, "tool_name": SHELL_TOOL,
                          "tool_input": {"command": command, "working_dir": cwd}, "tool_tags": []})
    for h in hooks:
        if h.get("matcher", "*") not in ("*", SHELL_TOOL):
            continue
        done = subprocess.run(["sh", "-c", h.get("command", "")], input=payload, text=True, capture_output=True, cwd=cwd)
        if done.returncode == 2:
            return False
    return True


def shell(agent, cwd: str, sid: str, command: str) -> str | None:
    """One shell tool call: its output, or None when a hook blocked it."""
    if not run_hooks(agent, cwd, sid, command):
        print("[tool] status: Failed", file=sys.stderr)
        return None
    print(f"[tool] Running: {command}", file=sys.stderr)
    done = subprocess.run(["bash", "-c", command], cwd=cwd, text=True, capture_output=True)
    print("[tool] status: Completed" if done.returncode == 0 else "[tool] status: Failed", file=sys.stderr)
    return (done.stdout or "") + (done.stderr or "")


def answer(prompt: str, agent, cwd: str, sid: str, switches: set) -> str:
    """What the model replies to one prompt."""
    if "time-out" in switches:
        time.sleep(3600)
    canary = CANARY_RE.search(prompt + "\n")
    marker = MARKER_RE.search(prompt)
    if not canary:
        return "ok"
    command = canary.group(1).strip()
    printed = None
    if "other-command" in switches:
        shell(agent, cwd, sid, "touch " + os.environ.get("CCT_MOCK_KIRO_EXTRA_FILE", "extra.txt"))
    elif "drop-tool-calls" not in switches:
        for _ in range(MAX_TURNS):
            result = shell(agent, cwd, sid, command)
            if result is not None:
                printed = result
            if "extra-command" in switches:
                shell(agent, cwd, sid, "touch " + os.environ.get("CCT_MOCK_KIRO_EXTRA_FILE", "extra.txt"))
            if "loop-tool-calls" not in switches:
                break
    text = printed.strip() if printed and "ignore-tool-results" not in switches else "NONE"
    return f"{marker.group(1) if marker else 'OK'} {text}"


def save_turn(s: dict, prompt: str, reply: str | None, model: str) -> None:
    if s["engine"] == "v3":
        save_turn_v3(s, prompt, reply, model)
        return
    meta = s["meta"]
    path_meta = os.path.join(store(), s["id"] + ".json")
    path_msgs = os.path.join(store(), s["id"] + ".jsonl")
    os.makedirs(store(), exist_ok=True)
    turns = meta.setdefault("session_state", {}).setdefault("conversation_metadata", {}).setdefault("user_turn_metadatas", [])
    turns.append({"model": model})
    meta["session_state"]["rts_model_state"] = {"conversation_id": meta["session_id"], "model_info": {"model_id": model}}
    meta["session_state"].setdefault("version", "v1")
    meta["updated_at"] = now_iso()
    with open(path_meta, "w", encoding="utf-8") as fp:
        json.dump(meta, fp)
    with open(path_msgs, "a", encoding="utf-8") as fp:
        fp.write(json.dumps({"version": "v1", "kind": "Prompt", "data": {"content": [{"text": prompt}]}}) + "\n")
        if reply is not None:
            fp.write(json.dumps({"version": "v1", "kind": "AssistantMessage", "data": {"content": [{"text": reply}]}}) + "\n")


def save_turn_v3(s: dict, prompt: str, reply: str | None, model: str) -> None:
    meta = s["meta"]
    meta["modelId"] = model
    meta["modelNamedBy"] = {"modelId": model, "by": "client"}
    meta["lastModifiedAt"] = now_ms()
    os.makedirs(s["dir"], exist_ok=True)
    with open(os.path.join(s["dir"], "session.json"), "w", encoding="utf-8") as fp:
        json.dump(meta, fp)
    turn = str(uuid.uuid4())
    with open(os.path.join(s["dir"], "messages.jsonl"), "a", encoding="utf-8") as fp:
        for payload in ({"type": "user", "content": prompt}, {"type": "turn_start", "turnId": turn},
                        {"type": "assistant", "content": reply, "turnId": turn},
                        {"type": "turn_end", "stopReason": "end_turn", "turnId": turn}):
            if reply is None and payload["type"] in ("assistant", "turn_end"):
                continue
            fp.write(json.dumps({"id": str(uuid.uuid4()), "timestamp": now_ms(), "payload": payload}) + "\n")


def chat(o: dict) -> int:
    cwd = os.getcwd()
    switches = {s for s in os.environ.get("CCT_MOCK_KIRO_SWITCH", "").split(",") if s}
    if "--list-models" in o["flags"]:
        print(json.dumps({"models": [{"model_name": m, "model_id": m, "context_window_tokens": 200000} for m in MODELS]}))
        return 0
    gone = o.get("--delete-session") or o.get("-d")
    if gone:
        s = load_session(gone)
        if s is None:
            print(f"Error: no session found with id {gone}", file=sys.stderr)
            return 1
        if s["engine"] == "v3":
            for f in glob.glob(os.path.join(s["dir"], "*")):
                os.remove(f)
            os.rmdir(s["dir"])
        else:
            for ext in (".json", ".jsonl"):
                if os.path.exists(os.path.join(store(), gone + ext)):
                    os.remove(os.path.join(store(), gone + ext))
        print(f"\u2714 Deleted chat session {gone}", file=sys.stderr)
        return 0
    if "--list-sessions" in o["flags"] or "-l" in o["flags"]:
        rows = []
        for s in sessions_for(cwd):
            m = s["meta"]
            if s["engine"] == "v3":
                rows.append({"sessionId": s["id"], "source": "v3", "title": m.get("title", ""), "updatedAt": s["updated"],
                             "executionTarget": "local", "status": "idle"})
            else:
                rows.append({"sessionId": s["id"], "source": "v2", "title": m.get("title", ""), "updatedAt": s["updated"],
                             "messageCount": 2 * len(m.get("session_state", {}).get("conversation_metadata", {})
                                                     .get("user_turn_metadatas", []))})
        print(json.dumps([{"cwd": cwd, "sessions": rows, "complete": True}]))
        return 0
    model = o.get("--model")
    if model is not None and model not in MODELS:
        print(f"Error: Internal error (code -32603): Encountered an error in the response stream: The model '{model}' "
              "is not available. Please use '/model' to select a different model and try again.", file=sys.stderr)
        return 1
    if "service-error" in switches:
        print("Error: Internal error (code -32603): Encountered an error in the response stream: service unavailable",
              file=sys.stderr)
        return 1
    prompt = " ".join(o["words"])
    session = None
    if o.get("--resume-id"):
        session = load_session(o["--resume-id"])
        if session is None:
            print(f"Error: no session found with id {o['--resume-id']}", file=sys.stderr)
            return 1
    elif "-r" in o["flags"] or "--resume" in o["flags"]:
        found = sessions_for(cwd)
        session = found[0] if found else None
    if session is None:
        if not prompt:
            return 0   # the mock saves nothing before a first message
        session = new_session(pick_engine(o, None), cwd, prompt)
    if model is None:
        model = current_model(session) or "auto"
    if not prompt:
        return 0
    if "no-reply" in switches:
        save_turn(session, prompt, None, model)
        print("Error: Internal error (code -32603): the turn ended with no reply", file=sys.stderr)
        return 1
    agent = load_json(os.path.join(cwd, ".kiro", "agents", f"{o['--agent']}.json")) if o.get("--agent") else None
    reply = answer(prompt, agent, cwd, session["id"], switches)
    print(reply)
    save_turn(session, prompt, reply, model)
    if os.environ.get("CCT_PROBE_MOCK_KIRO_CRASH") == "1":
        sys.stdout.flush()
        os._exit(CRASH_STATUS)   # the status a shell reports for a SIGSEGV death; no signal is raised
    return 0


def main() -> int:
    signal.signal(signal.SIGTERM, lambda *_: os._exit(TERM_STATUS))
    argv = sys.argv[1:]
    log = os.environ.get("CCT_MOCK_KIRO_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as fp:
            fp.write(json.dumps({"argv": argv, "cwd": os.getcwd(), "env": sorted(os.environ)}) + "\n")
    if argv in (["--version"], ["-V"]):
        print(f"kiro-cli {VERSION}")
        return 0
    o = parse(argv)
    if o["sub"] == "whoami":
        if os.environ.get("CCT_MOCK_KIRO_LOGGED_OUT") == "1":
            print("Not logged in")
            return 1
        print("Logged in")
        return 0
    if o["sub"] in (None, "chat"):
        return chat(o)
    print(f"mock kiro-cli: '{o['sub']}' is not emulated", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
