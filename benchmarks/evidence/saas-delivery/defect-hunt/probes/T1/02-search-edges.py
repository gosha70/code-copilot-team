"""R1/R4: empty search, blanks, null description, text spanning title+description, NUL, broken UTF-8, 100/101 characters."""
from common import *
def check(V, a):
    _, h = a.user(); bad = []
    a.add(h, "alpha", "beta"); a.add(h, "two  blanks"); a.add(h, "x" * 255, "y" * 255); a.add(h, "e", ""); a.add(h, "😀" * 200)
    def ex(n, name, **p):
        r = a.raw(h, **p)
        got = r.json()["count"] if r.status_code == 200 else r.status_code
        if got != n: bad.append((name, got, n))
    ex(5, "empty", search=""); ex(1, "two blanks", search="  "); ex(1, "one blank", search=" "); ex(0, "padded not trimmed", search=" alpha")
    ex(0, "span", search="alphabeta"); ex(0, "span blank", search="alpha beta"); ex(0, "NUL", search="a\x00"); ex(0, "NUL only", search="\x00")
    ex(1, "100", search="x" * 100); ex(422, "101", search="x" * 101); ex(1, "100 emoji", search="😀" * 100); ex(422, "101 emoji", search="😀" * 101)
    ex(0, "100 percent", search="%" * 100); ex(422, "101 blanks", search=" " * 101); ex(0, "none", search="none"); ex(0, "null", search="null")
    for q in ("%FF", "%ED%A0%80", "%00", "a%00b", "%C0%80"):
        r = a.c.get(a.url + "/items/?search=" + q, headers=h)
        if r.status_code >= 500 or (r.status_code == 200 and r.json()["count"]): bad.append((q, r.status_code))
    return not bad, f"21 cases, wrong (case, got, want): {bad}"
run(check)
