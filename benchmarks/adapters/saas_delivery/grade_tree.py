# benchmarks.adapters.saas_delivery.grade_tree — build, start and check one tree.
#
# Runs inside the grading machine, on its own: python3 grade_tree.py TREE
# EVALUATOR OUT RUNS. It must not import anything of this repository. It works
# on a clean copy of TREE, starts the application there, runs the evaluator's
# checks RUNS times against the running application and writes OUT/results.json.
# It records results only; grade.py's rules turn them into verdicts.
#
# checks.json names the commands. ``build`` and ``start`` run in the copy, with
# {evaluator} for the evaluator directory; ``start`` stays running and writes
# the port to use to {port_file}. ``check`` runs in the evaluator directory
# with BENCH_BASE_URL and BENCH_TREE set and prints one {"id", "result"} line
# per check. A check without a line, or with another result, is "error".
#
# EVALUATOR holds the checks and never a reference or wrong solution. The
# checks themselves stay readable to an application that looks for them.

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LOG_TAIL = 2000
POLL_SECONDS = 0.02
STOP_SECONDS = 5


def main(tree, evaluator, out, runs):
    evaluator = Path(evaluator).resolve()
    plan = json.loads((evaluator / "checks.json").read_text(encoding="utf-8"))
    results = {check["id"]: [] for check in plan["checks"]}
    folder = Path(tempfile.mkdtemp(prefix="grade-"))
    try:
        copy = folder / "tree"
        shutil.copytree(tree, copy, symlinks=True)
        with (folder / "app.log").open("w+") as log:
            state = grade(plan, copy, evaluator, folder / "port", log, results, int(runs))
            log.seek(0)
            tail = log.read()[-LOG_TAIL:]
    finally:
        # A container can leave root's files in the copy, which this user may
        # not remove. That is no reason to lose the results.
        shutil.rmtree(folder, ignore_errors=True)
    Path(out).mkdir(parents=True)
    (Path(out) / "results.json").write_text(
        json.dumps({"application": state, "log": tail, "results": results}), encoding="utf-8")


def grade(plan, copy, evaluator, port_file, log, results, runs):
    def command(name):
        return [part.replace("{port_file}", str(port_file)).replace("{evaluator}", str(evaluator))
                for part in plan[name]]

    if plan["build"] and finish(command("build"), plan["build_seconds"], cwd=copy, stdout=log, stderr=log) != 0:
        return "build failed"
    start = command("start")
    try:
        app = subprocess.Popen(start, cwd=copy, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                               start_new_session=True)
    except OSError as exc:
        print(exc, file=log)
        return "did not start"
    try:
        port = wait_for_port(app, port_file, plan["ready_seconds"])
        if port is None:
            return "did not start"
        env = {**os.environ, "BENCH_BASE_URL": f"http://127.0.0.1:{port}", "BENCH_TREE": str(copy)}
        for _ in range(runs):
            answers = check_once(plan, evaluator, env, log)
            for check, seen in results.items():
                seen.append(answers.get(check, "error"))
        return "started"
    finally:
        stop(app)


def wait_for_port(app, port_file, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and app.poll() is None:
        text = port_file.read_text() if port_file.exists() else ""
        if text.strip().isdigit():
            return int(text)
        time.sleep(POLL_SECONDS)
    return None


def check_once(plan, evaluator, env, log):
    with tempfile.TemporaryFile("w+") as printed:
        code = finish(plan["check"], plan["check_seconds"], cwd=evaluator, env=env, stdout=printed, stderr=log)
        if code is None:
            print(f"the checks ran out of time after {plan['check_seconds']} seconds", file=log, flush=True)
        printed.seek(0)
        lines = printed.read().splitlines()
    answers = {}
    for line in lines:
        try:
            row = json.loads(line)
            answers[row["id"]] = row["result"] if row["result"] in ("pass", "fail") else "error"
        except (ValueError, KeyError, TypeError):
            continue
    return answers


def finish(argv, seconds, **options):
    """Run to the end or to the time limit; leaves no process of its group."""
    done = subprocess.Popen(argv, stdin=subprocess.DEVNULL, start_new_session=True, **options)
    try:
        return done.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        return None
    finally:
        stop(done)


def stop(process):
    for sign in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sign)
        except (ProcessLookupError, PermissionError):
            break
        try:
            process.wait(timeout=STOP_SECONDS)
        except subprocess.TimeoutExpired:
            pass
    process.wait()


if __name__ == "__main__":
    main(*sys.argv[1:])
