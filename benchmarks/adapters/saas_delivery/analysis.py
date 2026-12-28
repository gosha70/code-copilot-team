# benchmarks.adapters.saas_delivery.analysis — the comparison of FR-25, FR-26.
#
# Tasks are the sample: the input is one difference per task. Fixed before any
# run: a 95% paired t-interval over tasks decides the wording, and the exact
# two-sided sign-flip test stands beside it. When every task has the same
# difference there is no spread and no interval, and the exact test decides.

from __future__ import annotations

import itertools
import math
import statistics
from typing import Optional, Sequence

# Two-sided 95% points of Student's t, by degrees of freedom (tasks - 1).
_T95 = (12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228,
        2.201, 2.179, 2.160, 2.145, 2.131, 2.120, 2.110, 2.101, 2.093)
MAX_TASKS = len(_T95) + 1
ALPHA = 0.05
GOOD_CHANCE = 0.8
_EPSILON = 1e-12

DIFFERENCE = "a difference on these tasks"
NOT_DISTINGUISHED = "not distinguished"


def compare(differences: Sequence[float]) -> dict:
    """Mean, interval, exact p, wording and what the sample could have shown.
    All are shares: 0.1 is ten points."""
    n = len(differences)
    if n > MAX_TASKS:
        raise ValueError(f"at most {MAX_TASKS} tasks; got {n}")
    out: dict = {"tasks": n, "mean": statistics.fmean(differences) if n else None,
                 "interval": None, "p": sign_flip_p(differences) if n else None,
                 "detectable": None, "wording": NOT_DISTINGUISHED, "tests_agree": None}
    if n < 2:
        return out  # one task has no spread, so there is no interval
    if max(differences) - min(differences) <= _EPSILON:
        out["wording"] = DIFFERENCE if out["p"] < ALPHA else NOT_DISTINGUISHED
        return out
    spread = statistics.stdev(differences) / math.sqrt(n)
    half = _T95[n - 2] * spread
    low, high = out["mean"] - half, out["mean"] + half
    apart = low > _EPSILON or high < -_EPSILON
    out["interval"] = (low, high)
    # Normal approximation of what specs/saas-delivery-benchmark/power simulates.
    out["detectable"] = half + statistics.NormalDist().inv_cdf(GOOD_CHANCE) * spread
    out["wording"] = DIFFERENCE if apart else NOT_DISTINGUISHED
    out["tests_agree"] = apart == (out["p"] < ALPHA)
    return out


def sign_flip_p(differences: Sequence[float]) -> Optional[float]:
    """Exact two-sided sign-flip test: the share of sign patterns whose sum is
    at least as far from zero as the one seen."""
    seen = abs(sum(differences)) - _EPSILON
    patterns = itertools.product((1, -1), repeat=len(differences))
    hits = sum(abs(sum(s * d for s, d in zip(signs, differences))) >= seen for signs in patterns)
    return hits / 2 ** len(differences)
