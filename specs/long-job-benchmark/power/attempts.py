"""How many attempts per arm? One attempt is one job of six changes; its result is the number of problems left at the end.

Counts vary more than by pure chance (negative binomial: variance m + d*m^2). The test is the plan's: a two-sided
permutation test that swaps attempts only within a job, here two jobs with half of the attempts each (three attempts:
one job). Assumed, not measured: 8 problems per job in `plain`, and the two values of d.

    python3 attempts.py > results.txt      (about 20 seconds; seeded, always the same)
"""
import math
import random

RNG = random.Random(20261231)
MEAN, EXPERIMENTS, SHUFFLES = 8, 600, 400


def count(mean: float, d: float) -> int:
    limit, k, p = math.exp(-RNG.gammavariate(1 / d, mean * d)), 0, 1.0
    while True:
        p *= RNG.random()
        if p <= limit:
            return k
        k += 1


def p_value(jobs: list[tuple[list[int], list[int]]]) -> float:
    seen = abs(sum(sum(a) - sum(b) for a, b in jobs))
    hits = 0
    for _ in range(SHUFFLES):
        difference = 0
        for a, b in jobs:
            both = a + b
            difference += 2 * sum(RNG.sample(both, len(a))) - sum(both)
        hits += abs(difference) >= seen
    return (hits + 1) / (SHUFFLES + 1)


def shown(attempts: int, reduction: float, d: float) -> float:
    sizes = [3] if attempts == 3 else [attempts // 2] * 2
    clear = 0
    for _ in range(EXPERIMENTS):
        jobs = [([count(MEAN, d) for _ in range(n)], [count(MEAN * (1 - reduction), d) for _ in range(n)]) for n in sizes]
        clear += p_value(jobs) < 0.05
    return clear / EXPERIMENTS


print("How often a true difference shows (p < 0.05):")
for reduction in (0.0, 0.25, 0.5):
    for d in (0.05, 0.15):
        cells = "  ".join(f"{n} per arm: {shown(n, reduction, d):4.0%}" for n in (3, 4, 6, 8, 10))
        print(f"reduction {reduction:4.0%}, d = {d}:  {cells}")
