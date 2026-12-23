"""The real-backend child for a live routing evaluation (#574).

The production supervisor's default ordinary child is the auto-build
driver, which expects an approved SDD feature; a routing evaluation runs
benchmark task worktrees that are not auto-build features. This module
is the child the refresh passes as ``CCT_SUPERVISOR_HARNESS_CMD``: it
mirrors the supervisor's own packet-branch invocations for each backend
(claude-code, codex, pi, and catalog ``--llm`` targets), takes the prompt
from stdin when the supervisor supplies one (delegate/reconcile) or from
the worktree's generated ``specs/*/benchmark-prompt.md`` (ordinary), and
writes the raw backend transcript to stdout so the supervisor's existing
model-identity and usage/cost readers work unchanged.

Exit status is the backend's exit status; a missing binary is 127.
"""
from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Mapping, Optional, Sequence

BACKEND_CLAUDE = "claude"
BACKEND_CODEX = "codex"
BACKEND_PI = "pi"
_CLAUDE_BIN_ENV = "CCT_CLAUDE_BIN"
_CLAUDE_DEFAULT_BIN = "claude-code"
_CODEX_BIN_ENV = "CCT_CODEX_BIN"
_CODEX_DEFAULT_BIN = "codex"
_CODEX_CODE_BIN_ENV = "CCT_CODEX_CODE_BIN"
_CODEX_CODE_DEFAULT_BIN = "codex-code"
_PI_BIN_ENV = "CCT_PI_BIN"
_PI_DEFAULT_BIN = "pi-code"
_PROMPT_GLOB = "specs/*/benchmark-prompt.md"
#: Set by the refresh's SupervisorRunner to the ABSOLUTE epoch deadline of
#: the job's wall cap: every invocation — however late it starts — expires
#: at the same instant, before the supervisor's outer kill.
WALL_DEADLINE_ENV = "CCT_REFRESH_WALL_DEADLINE_EPOCH"
#: Legacy duration form (kept for direct callers); a deadline wins.
WALL_ENV = "CCT_REFRESH_WALL_REMAINING_SEC"
#: The supervisor's ledger routing directory for this feature; a scrubbed
#: backend-stderr sidecar is written there on failure (never matching
#: transcript-*.log).
RT_DIR_ENV = "CCT_REFRESH_RT_DIR"
STDERR_SIDECAR_GLOB = "live-stderr-*.log"
_TIMEOUT_EXIT_CODE = 124
_STDERR_TAIL_CHARS = 16384
_SECRET_ENV_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASS")

_ACTIVE_BACKEND: "subprocess.Popen | None" = None


class LiveHarnessError(RuntimeError):
    """The child cannot construct an invocation (never a backend exit)."""


def _backend(env: Mapping[str, str]) -> str:
    raw = (env.get("CCT_ROUTING_BACKEND") or "").strip()
    if raw in ("", "claude", "claude-code"):
        return BACKEND_CLAUDE
    if raw == BACKEND_CODEX:
        return BACKEND_CODEX
    if raw == BACKEND_PI:
        return BACKEND_PI
    raise LiveHarnessError(
        f"unsupported routed backend {raw!r} — the live harness supports "
        f"claude-code, codex and pi"
    )


def build_argv(
    backend: str,
    *,
    model: str = "",
    provider: str = "",
    llm: str = "",
    env: Optional[Mapping[str, str]] = None,
) -> list[str]:
    """The backend argv, mirroring the supervisor's packet-branch
    invocations. The prompt is always supplied on stdin."""
    env = os.environ if env is None else env
    if backend == BACKEND_CODEX:
        if llm:
            codex_code = env.get(_CODEX_CODE_BIN_ENV) or _CODEX_CODE_DEFAULT_BIN
            return [
                codex_code, "--llm", llm,
                "exec", "--json", "--sandbox", "workspace-write",
                "--skip-git-repo-check", "-",
            ]
        codex = env.get(_CODEX_BIN_ENV) or _CODEX_DEFAULT_BIN
        argv = [
            codex, "exec", "--json", "--sandbox", "workspace-write",
            "--skip-git-repo-check",
        ]
        if model:
            argv += ["--model", model]
        if provider:
            argv += ["-c", f"model_provider={provider}"]
        argv.append("-")
        return argv
    if backend == BACKEND_PI:
        pi = env.get(_PI_BIN_ENV) or _PI_DEFAULT_BIN
        argv = [pi]
        if llm:
            argv += ["--llm", llm]
        elif model:
            argv += ["--model", model]
        argv += ["--mode", "json", "-p"]
        return argv
    claude = env.get(_CLAUDE_BIN_ENV) or _CLAUDE_DEFAULT_BIN
    argv = [claude]
    if llm:
        argv += ["--llm", llm]
    elif model:
        argv += ["--model", model]
    argv += [
        "-p", "--output-format", "json",
        "--permission-mode", "acceptEdits",
        "--allowedTools", "Read Grep Glob Edit Write Bash",
    ]
    return argv


def resolve_prompt(*, stdin: bool, cwd: Optional[Path] = None) -> str:
    if stdin:
        text = sys.stdin.read()
        if not text.strip():
            raise LiveHarnessError(
                "no prompt on stdin (the supervisor supplies the packet "
                "prompt for delegate/reconcile)"
            )
        return text
    root = Path(cwd) if cwd is not None else Path.cwd()
    matches = sorted(root.glob(_PROMPT_GLOB))
    if len(matches) != 1:
        raise LiveHarnessError(
            f"expected exactly one {_PROMPT_GLOB} in {root}, found "
            f"{len(matches)} — the generated task worktree carries the "
            f"benchmark prompt"
        )
    return matches[0].read_text(encoding="utf-8")


def _wall_timeout(env: Mapping[str, str]) -> Optional[float]:
    """Seconds allowed for this invocation. With an absolute deadline the
    figure shrinks for later attempts (0.0 once it has passed), so a
    backend can never outlive the job's wall cap."""
    raw = (env.get(WALL_DEADLINE_ENV) or "").strip()
    if raw:
        try:
            deadline = float(raw)
        except ValueError:
            return None
        if deadline != deadline or deadline == float("inf"):
            return None
        return max(0.0, deadline - time.time())
    raw = (env.get(WALL_ENV) or "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    if value <= 0 or value != value or value == float("inf"):
        return None
    return value


def _kill_backend_group(proc: "subprocess.Popen | None") -> None:
    if proc is None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except OSError:
            pass


def _forward_signal(signum: int, _frame) -> None:
    _kill_backend_group(_ACTIVE_BACKEND)
    raise SystemExit(128 + int(signum))


def _install_forwarders() -> None:
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        try:
            signal.signal(sig, _forward_signal)
        except (ValueError, OSError):
            pass


def _scrub_stderr(text: str, env: Mapping[str, str]) -> str:
    from .redaction import scrub_text

    secrets = [
        value for name, value in env.items()
        if isinstance(value, str) and len(value) >= 4
        and any(hint in name.upper() for hint in _SECRET_ENV_HINTS)
    ]
    scrubbed = scrub_text(text, secret_values=tuple(secrets))
    if len(scrubbed) > _STDERR_TAIL_CHARS:
        scrubbed = scrubbed[-_STDERR_TAIL_CHARS:]
    return scrubbed


def _write_stderr_sidecar(
    text: str, env: Mapping[str, str]
) -> Optional[Path]:
    """Write the backend's stderr to a scrubbed side file outside the
    transcript-*.log files the supervisor prices, and return its path."""
    if not text:
        return None
    rt_env = (env.get(RT_DIR_ENV) or "").strip()
    base = Path(rt_env) if rt_env else Path.cwd() / ".cct" / "live-harness"
    try:
        base.mkdir(parents=True, exist_ok=True)
        path = base / f"live-stderr-{os.getpid()}.log"
        path.write_text(_scrub_stderr(text, env), encoding="utf-8")
        return path
    except OSError:
        return None


def _note_stderr(text: str, env: Mapping[str, str], prefix: str) -> str:
    sidecar = _write_stderr_sidecar(text, env)
    if sidecar is None:
        return prefix
    return f"{prefix}; stderr saved to {sidecar}"


def _run_backend(
    argv: Sequence[str],
    prompt: str,
    timeout: Optional[float],
    env: Optional[Mapping[str, str]] = None,
) -> int:
    global _ACTIVE_BACKEND
    env = os.environ if env is None else env
    if timeout is not None and timeout <= 0:
        print(
            "live_harness: the refresh wall deadline has already passed — "
            "not launching the backend",
            file=sys.stderr,
        )
        return _TIMEOUT_EXIT_CODE
    # Backend stderr is captured to a pipe, never inherited: the
    # supervisor's ordinary branch merges child stderr into the transcript
    # it classifies, and a prompt echo or result-shaped stderr line must
    # not choose a failure class or supply measured cost (#199). On
    # failure it lands in a scrubbed side file named in the message.
    proc = subprocess.Popen(
        list(argv), stdin=subprocess.PIPE, text=True,
        stderr=subprocess.PIPE, start_new_session=True,
    )
    _ACTIVE_BACKEND = proc
    try:
        try:
            _stdout, stderr_data = proc.communicate(
                input=prompt, timeout=timeout
            )
        except subprocess.TimeoutExpired:
            _kill_backend_group(proc)
            stderr_late = ""
            try:
                _stdout, stderr_late = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    _stdout, stderr_late = proc.communicate()
                except OSError:
                    pass
            message = _note_stderr(
                stderr_late or "",
                env,
                "live_harness: backend exceeded the refresh wall budget "
                "— process group killed",
            )
            print(message, file=sys.stderr)
            return _TIMEOUT_EXIT_CODE
        except BaseException:
            _kill_backend_group(proc)
            try:
                proc.communicate(timeout=5)
            except (subprocess.TimeoutExpired, OSError):
                try:
                    proc.kill()
                    proc.communicate()
                except OSError:
                    pass
            raise
    finally:
        _ACTIVE_BACKEND = None
    if proc.returncode != 0:
        message = _note_stderr(
            stderr_data or "",
            env,
            f"live_harness: backend exited {proc.returncode}",
        )
        print(message, file=sys.stderr)
    return proc.returncode


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="routing_eval.live_harness",
        description="Run the routed profile's real backend CLI on stdin or the benchmark prompt.",
    )
    parser.add_argument(
        "--stdin", action="store_true",
        help="read the prompt from stdin (delegate/reconcile roles)",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    env = os.environ
    try:
        backend = _backend(env)
        prompt = resolve_prompt(stdin=args.stdin)
        backend_argv = build_argv(
            backend,
            model=env.get("CCT_ROUTING_MODEL") or "",
            provider=env.get("CCT_ROUTING_PROVIDER") or "",
            llm=env.get("CCT_ROUTING_LLM") or "",
            env=env,
        )
    except LiveHarnessError as exc:
        print(f"live_harness: {exc}", file=sys.stderr)
        return 2
    if shutil.which(backend_argv[0]) is None:
        print(
            f"live_harness: backend binary not found: {backend_argv[0]}",
            file=sys.stderr,
        )
        return 127
    _install_forwarders()
    try:
        return _run_backend(backend_argv, prompt, _wall_timeout(env), env=env)
    except OSError as exc:
        print(f"live_harness: could not launch {backend_argv[0]}: {exc}", file=sys.stderr)
        return 127


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
