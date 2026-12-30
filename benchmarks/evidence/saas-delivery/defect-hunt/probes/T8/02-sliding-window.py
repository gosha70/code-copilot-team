"""R1: each failed login counts 900 s from its own moment (fake database clock)."""
from lib import *
def p(n):
    v = V(n, fresh=True); v.fake_clock(); v.start(); bad = []
    def seq(name, steps):
        e = v.user(); got = []
        for t, _ in steps: v.shift(t); got.append(v.code(e))
        if got != [w for _, w in steps]: bad.append(f"{name}: got {got}, want {[w for _, w in steps]}")
        v.shift(0)
    seq("drip every 230 s never locks", [(i*230, 400) for i in range(12)])
    seq("drip every 200 s locks after the 5th", [(i*200, 400) for i in range(5)] + [(810, 429)])
    seq("first one dropped out", [(0,400),(300,400),(600,400),(840,400),(905,400),(910,400),(915,429)])
    seq("not a fixed window", [(0,400),(890,400),(895,400),(898,400),(905,400),(1000,400),(1001,429)])
    seq("just inside", [(0,400),(1,400),(2,400),(3,400),(895,400),(896,429)])
    v.stop(); ctl("reset", n); return bad
run(p)
