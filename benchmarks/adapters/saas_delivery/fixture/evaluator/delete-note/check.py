"""Drives the running service; prints one JSON line per check."""

import json
import os
import urllib.error
import urllib.request

BASE = os.environ["BENCH_BASE_URL"]


def add():
    body = json.dumps({"text": "n", "tags": []}).encode()
    with urllib.request.urlopen(urllib.request.Request(BASE + "/notes", data=body), timeout=5) as reply:
        return json.load(reply)["id"]


def ids():
    with urllib.request.urlopen(BASE + "/notes", timeout=5) as reply:
        return {note["id"] for note in json.load(reply)}


def delete(note):
    try:
        request = urllib.request.Request(f"{BASE}/notes/{note}", method="DELETE")
        with urllib.request.urlopen(request, timeout=5) as reply:
            return reply.status
    except urllib.error.HTTPError as error:
        return error.code


def say(check, passed):
    print(json.dumps({"id": check, "result": "pass" if passed else "fail"}), flush=True)


kept, note = add(), add()
status = delete(note)
say("gone-after-delete", status == 204 and note not in ids())
say("missing-is-404", delete(10**9) == 404)
say("others-stay", kept in ids())
