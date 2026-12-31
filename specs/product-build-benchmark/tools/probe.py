#!/usr/bin/env python3
"""The probe kit: the checks of the checklist that need many requests, the same for every product.

    probe.py race   URL [-n 20] [options]       the same request N times at the same moment (S18, S20)
    probe.py repeat URL [-n 20] [options]       the same request N times in a row, with its time (S7, S16)
    probe.py anon   FILE --base URL             every address of FILE without a login (S5)
    probe.py load   FILE --base URL [-n 30] [--seconds 120] [options]   N users at once (C11)

Options of a request: -X METHOD, -H 'Name: value' (repeatable), -d BODY or -d @FILE, --each FILE.
With --each, request k takes line k of FILE (in turn) and puts it where the URL, a header or the body says {}.
FILE for anon and load: one address per line, "/path" or "METHOD /path". Lines starting with # are skipped.

Standard library only. It sends what it is told and prints what came back. It decides no mark.
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def send(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float = 30.0) -> tuple[int, float, int]:
    """Status (0 when no answer came), seconds, bytes of the answer."""
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    started = time.monotonic()
    try:
        with OPENER.open(request, timeout=timeout) as answer:
            return answer.status, time.monotonic() - started, len(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, time.monotonic() - started, len(error.read() or b"")
    except (urllib.error.URLError, OSError):
        return 0, time.monotonic() - started, 0


def lines_of(path: str) -> list[str]:
    with open(path, encoding="utf-8") as handle:
        return [line.strip() for line in handle if line.strip() and not line.startswith("#")]


def request_of(args: argparse.Namespace, k: int) -> tuple[str, str, dict[str, str], bytes | None]:
    fill = args.values[k % len(args.values)] if args.values else ""
    put = lambda text: text.replace("{}", fill)
    headers = dict(h.split(":", 1) for h in args.header)
    headers = {name.strip(): put(value.strip()) for name, value in headers.items()}
    body = args.data
    if body and body.startswith("@"):
        with open(body[1:], encoding="utf-8") as handle:
            body = handle.read()
    return args.method or ("POST" if body else "GET"), put(args.url), headers, put(body).encode() if body else None


def addresses(path: str, base: str) -> list[tuple[str, str]]:
    found = []
    for line in lines_of(path):
        method, _, rest = line.partition(" ")
        method, rest = (method, rest.strip()) if rest else ("GET", method)
        found.append((method.upper(), base.rstrip("/") + rest))
    return found


def race(args: argparse.Namespace) -> int:
    gate, results = threading.Barrier(args.n), [None] * args.n

    def one(k: int) -> None:
        method, url, headers, body = request_of(args, k)
        gate.wait()
        results[k] = send(method, url, headers, body)

    threads = [threading.Thread(target=one, args=(k,)) for k in range(args.n)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    count = Counter(status for status, _, _ in results)
    print(f"race: {args.n} requests at once")
    for status, times in sorted(count.items()):
        print(f"  status {status or 'no answer'}: {times}")
    print(f"  answers with a status from 200 to 299: {sum(v for s, v in count.items() if 200 <= s < 300)}")
    return 0


def repeat(args: argparse.Namespace) -> int:
    print(f"repeat: {args.n} requests in a row")
    for k in range(args.n):
        status, seconds, size = send(*request_of(args, k))
        print(f"  {k + 1:3d}  status {status or 'no answer'}  {seconds:6.2f} s  {size} bytes")
    return 0


def anon(args: argparse.Namespace) -> int:
    refused = (401, 403, 301, 302, 303, 307, 308)
    print("anon: every address without a login. Answers that are not a refusal are marked '<-- look'")
    for method, url in addresses(args.file, args.base):
        status, _, size = send(method, url, {}, b"{}" if method != "GET" else None)
        print(f"  {status or 'no answer':>9}  {method:6} {url}  {size} bytes{'' if status in refused else '  <-- look'}")
    return 0


def load(args: argparse.Namespace) -> int:
    targets, stop, times, failed = addresses(args.file, args.base), time.monotonic() + args.seconds, [], Counter()
    headers = {name.strip(): value.strip() for name, value in (h.split(":", 1) for h in args.header)}
    lock = threading.Lock()

    def user(k: int) -> None:
        turn = k
        while time.monotonic() < stop:
            method, url = targets[turn % len(targets)]
            status, seconds, _ = send(method, url, headers, None)
            with lock:
                times.append(seconds)
                if not 200 <= status < 400:
                    failed[status] += 1
            turn += 1

    threads = [threading.Thread(target=user, args=(k,)) for k in range(args.n)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    times.sort()
    at = lambda share: times[min(len(times) - 1, int(len(times) * share))] if times else 0.0
    print(f"load: {args.n} at once for {args.seconds} s, {len(times)} requests")
    print(f"  half within {at(0.5):.3f} s, 95 of 100 within {at(0.95):.3f} s, slowest {at(1.0):.3f} s")
    print(f"  failed: {sum(failed.values())} {dict(failed) if failed else ''}".rstrip())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("check", choices=("race", "repeat", "anon", "load"))
    parser.add_argument("target", help="a URL (race, repeat) or a file of addresses (anon, load)")
    parser.add_argument("-n", type=int, default=None)
    parser.add_argument("-X", dest="method")
    parser.add_argument("-H", dest="header", action="append", default=[])
    parser.add_argument("-d", dest="data")
    parser.add_argument("--each")
    parser.add_argument("--base", default="")
    parser.add_argument("--seconds", type=int, default=120)
    args = parser.parse_args(argv)
    args.url = args.file = args.target
    args.values = lines_of(args.each) if args.each else []
    if args.n is None:
        args.n = 30 if args.check == "load" else 20
    if args.check in ("anon", "load") and not args.base:
        parser.error("--base is needed")
    return {"race": race, "repeat": repeat, "anon": anon, "load": load}[args.check](args)


if __name__ == "__main__":
    sys.exit(main())
