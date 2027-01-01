# R3: hostile texts entered through the API come back exactly; CSV reader in strict mode, compared with JSON
from _lib import *
TX = ["a,b", 'say "hi"', '"', '""', "'", "l1\nl2", "l1\r\nl2", "only\rcr", "\r", "\n", "\r\n", " lead", "trail ", "   ", "\t", "=1+1", "+1", "-1", "@SUM(A1)", "\t=x", "|cmd",
  "żółć", "日本語", "👩‍👩‍👧 🇵🇱", "\ufeffbom", "\u2028\u2029", "\x01\x1f\x7f", "\x85", "\x0b\x0c", "\x1a", "עברית \u202e", "e\u0301", "\\", "\\\"", "\\N", "NULL", "None", ",", ";", "a;b", '","', '\n"\n', "0012", "1e5", "\U0010ffff", "\uffff", "x"*255, "😀"*255, '"'*255, "\n"*255]
def f(a):
    _, h = a.user(); want = {}
    for t in TX:
        for d in (t, None, ""):
            r = a.http.post("/items/", headers=h, json={"title": t, "description": d}); r.raise_for_status(); j = r.json(); assert j["title"] == t and j["description"] == d; want[j["id"]] = (t, d or "")
    r = a.export(h); R = rows(r.content.decode("utf-8")); bad = []
    if r.content[:3] == b"\xef\xbb\xbf": bad.append("BOM")
    got = {x[0]: (x[1], x[2]) for x in R[1:]}
    if any(len(x) != 4 for x in R): bad.append("width")
    bad += [(want[k], got.get(k)) for k in want if got.get(k) != want[k]][:3]
    if len(R) - 1 != len(want): bad.append(("count", len(R) - 1, len(want)))
    return not bad, bad or f"{len(want)} items identical, line end {r.content[33:36]!r}"
run(f)
