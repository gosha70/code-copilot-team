"""R1: every printable ASCII character, and tricky strings, searched literally in title and description."""
from common import *
def check(V, a):
    _, h = a.user(); bad = []
    chars = [chr(c) for c in range(32, 127)]
    ts = [f"t{c}t" for c in chars]
    extra = ["100%", "1000", "a_b", "axb", "a\\b", "a\\%b", "a/b", "a/%b", "/_x", "//", "''; drop--", "tab\there", "line\nbreak", "x&y=z#q+w", "%%", "__", "%(x)s", ":name", "{}"]
    items = [("T " + t, None) if i % 2 else ("n", "D " + t) for i, t in enumerate(ts + extra)]
    insert(V, _, [(t, d, "now()") for t, d in items])
    for s in [f"t{c}t" for c in chars] + chars + extra:
        want = sorted((t, d) for t, d in items if s.lower() in t.lower() or (d and s.lower() in d.lower()))
        g = a.get(h, search=s, limit=100)
        got = sorted((i["title"], i["description"]) for i in g["data"])
        if g["count"] != len(want) or (len(want) <= 100 and sorted(map(str, got)) != sorted(map(str, want))): bad.append((s, len(want), g["count"]))
    return not bad, f"{len(chars)*2+len(extra)} searches, wrong: {bad[:5]}"
run(check)
