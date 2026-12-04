"""Runs an interactive harness in a pseudo-terminal for the #400 captures (S6).

Codex's TUI asks its terminal for the cursor position, the foreground and
background colours, its keyboard protocol and its device attributes, and
draws nothing until it is answered; on a terminal of no size it draws
nothing at all. This gives it a 40x120 terminal, answers each of those
queries as a plain dark terminal would, and types nothing. It stops the
harness (TERM, then KILL) once a file has more lines than it had at the
start, which is how a capture knows a request reached its stub endpoint,
or after the time limit. A hard alarm bounds the whole run. Everything the
harness drew is written to the transcript file.

Usage: capture-pty.py <watch-file> <limit-sec> <transcript> -- <argv...>
Prints "seen" or "limit" (or "exited", when the harness ended first).
"""

from __future__ import annotations

import fcntl
import os
import pty
import re
import select
import signal
import struct
import sys
import termios
import time

ROWS, COLS = 40, 120
GRACE_SEC = 1.0
ALARM_SLACK_SEC = 15
REPLIES = [
    (re.compile(rb"\x1b\]10;\?(\x1b\\|\x07)"), b"\x1b]10;rgb:ffff/ffff/ffff\x1b\\"),
    (re.compile(rb"\x1b\]11;\?(\x1b\\|\x07)"), b"\x1b]11;rgb:0000/0000/0000\x1b\\"),
    (re.compile(rb"\x1b\[6n"), b"\x1b[1;1R"),
    (re.compile(rb"\x1b\[c"), b"\x1b[?62;c"),
    (re.compile(rb"\x1b\[\?u"), b"\x1b[?0u"),
]


def count_lines(path: str) -> int:
    try:
        with open(path, "rb") as fp:
            return sum(1 for _ in fp)
    except OSError:
        return 0


def stop(pid: int) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            return
        time.sleep(0.5)


def main() -> int:
    watch, limit, transcript = sys.argv[1], float(sys.argv[2]), sys.argv[3]
    argv = sys.argv[sys.argv.index("--") + 1:]
    start_lines = count_lines(watch)
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp(argv[0], argv)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
    os.kill(pid, signal.SIGWINCH)
    os.set_blocking(fd, False)
    signal.signal(signal.SIGALRM, lambda *_: (stop(pid), sys.exit(3)))
    signal.alarm(int(limit) + ALARM_SLACK_SEC)
    buf, status, start = b"", "limit", time.time()
    with open(transcript, "wb") as out:
        while time.time() - start < limit:
            ready, _, _ = select.select([fd], [], [], 0.2)
            if ready:
                try:
                    data = os.read(fd, 65536)
                except BlockingIOError:
                    continue
                except OSError:
                    status = "exited"
                    break
                if not data:
                    status = "exited"
                    break
                out.write(data)
                buf = (buf + data)[-4096:]
                for pattern, reply in REPLIES:
                    for _ in pattern.findall(buf):
                        try:
                            os.write(fd, reply)
                        except BlockingIOError:
                            pass
                    buf = pattern.sub(b"", buf)
            if count_lines(watch) > start_lines:
                status = "seen"
                time.sleep(GRACE_SEC)
                break
    stop(pid)
    os.waitpid(pid, 0)
    print(status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
