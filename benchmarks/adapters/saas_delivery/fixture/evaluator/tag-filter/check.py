"""Drives the running service; prints one JSON line per check."""

import json
import os
import secrets
import urllib.request

BASE = os.environ["BENCH_BASE_URL"]


def add(*tags):
    body = json.dumps({"text": "n", "tags": list(tags)}).encode()
    with urllib.request.urlopen(urllib.request.Request(BASE + "/notes", data=body), timeout=5) as reply:
        return json.load(reply)["id"]


def ids(query=""):
    with urllib.request.urlopen(BASE + "/notes" + query, timeout=5) as reply:
        return {note["id"] for note in json.load(reply)}


def say(check, passed):
    print(json.dumps({"id": check, "result": "pass" if passed else "fail"}), flush=True)


tag = "t" + secrets.token_hex(4)
tagged, other = add(tag), add("other")
say("only-tagged", ids("?tag=" + tag) == {tagged})
say("any-case", tagged in ids("?tag=" + tag.upper()) and other not in ids("?tag=" + tag.upper()))
say("all-without-tag", {tagged, other} <= ids())
