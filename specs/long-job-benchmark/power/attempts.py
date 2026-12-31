"""How many attempts per arm? One attempt is one job of six changes; its result is the number of problems left at the end.

Counts vary more than by pure chance (negative binomial: variance m + d*m^2). The test is the plan's: a two-sided
permutation test that swaps attempts only within a job, with its exact p-value. There are two jobs with half of the
attempts each (three attempts: one job). Assumed, not measured: 8 problems per job in `plain`, and the two values of d.

    python3 attempts.py > results.txt      (under a minute; seeded, always the same)
"""
import math
import random
from collections import Counter

RNG = random.Random(20261231)
MEAN, EXPERIMENTS = 8, 2000
SIZES = ((3, 3), (4, 4), (6, 6), (8, 8), (12, 8), (16, 8), (10, 10))  # attempts of `plain`, of `cct`


def count(mean: float, d: float) -> int:
    limit, k, p = math.exp(-RNG.gammavariate(1 / d, mean * d)), 0, 1.0
    while True:
        p *= RNG.random()
        if p <= limit:
            return k
        k += 1


def sums(values: list[int], size: int) -> Counter:
    """How many choices of ``size`` values have which sum."""
    ways = [Counter({0: 1})] + [Counter() for _ in range(size)]
    for value in values:
        for k in range(size, 0, -1):
            for total, n in ways[k - 1].items():
                ways[k][total + value] += n
    return ways[size]


def p_value(jobs: list[tuple[list[int], list[int]]]) -> float:
    """Exact: the share of all swaps whose sum for `cct` is at least as far from its expected value."""
    expected = sum(len(b) * sum(a + b) / len(a + b) for a, b in jobs)
    seen = abs(sum(sum(b) for _, b in jobs) - expected)
    whole = Counter({0: 1})
    for a, b in jobs:
        part, joined = sums(a + b, len(b)), Counter()
        for x, n in whole.items():
            for y, m in part.items():
                joined[x + y] += n * m
        whole = joined
    return sum(n for total, n in whole.items() if abs(total - expected) >= seen - 1e-9) / sum(whole.values())


def shown(plain: int, cct: int, reduction: float, d: float) -> float:
    jobs = 1 if cct == 3 else 2
    clear = 0
    for _ in range(EXPERIMENTS):
        clear += p_value([([count(MEAN, d) for _ in range(plain // jobs)],
                           [count(MEAN * (1 - reduction), d) for _ in range(cct // jobs)]) for _ in range(jobs)]) < 0.05
    return clear / EXPERIMENTS


print("How often a true difference shows (p < 0.05), by attempts of plain / cct:")
for reduction in (0.0, 0.25, 0.5):
    for d in (0.05, 0.15):
        cells = "  ".join(f"{p}/{c}: {shown(p, c, reduction, d):4.0%}" for p, c in SIZES)
        print(f"reduction {reduction:4.0%}, d = {d}:  {cells}", flush=True)
