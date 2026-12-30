"""R1 'Upper and lower case make no difference': words whose two cases differ by more than a one-to-one letter swap.
Decides on the Greek final sigma (same word, same length, only the case differs); German ss / sharp s is shown for information."""
from common import *
W = [("Greek final sigma", "οδος", "ΟΔΟΣ", True), ("Greek without sigma (control)", "νερο", "ΝΕΡΟ", True), ("capital sharp s (control)", "straße", "STRAẞE", True), ("German ß/SS (info only)", "straße", "STRASSE", False)]
def check(V, a):
    bad, info = [], []
    for name, l, u, counts in W:
        _, h = a.user(); a.add(h, l); a.add(h, u)
        for s in (l, u):
            g = a.get(h, search=s)
            if g["count"] != 2: (bad if counts else info).append(f"{name}: search {s} finds only {[i['title'] for i in g['data']]}")
    return not bad, "; ".join(bad) + " | info: " + "; ".join(info)
run(check)
