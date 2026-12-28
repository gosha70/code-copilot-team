# What the planned experiment can detect: a simulation, standard library only.
#
#   python3 specs/saas-delivery-benchmark/power/power.py > results.txt
#
# Design simulated: N tasks, K attempts per task and arm, the per-task difference
# d_t = (share of the CCT arm's K attempts that pass) - (the same for the plain
# arm), and the two analyses the spec fixes in advance:
#   - a 95% paired t-interval on the mean of d_t (the estimate that is reported);
#   - an exact two-sided sign-flip test on d_t (the check beside it).
# "Power" is the share of simulated experiments whose interval lies wholly above
# zero (or whose test gives p < 0.05 with a positive mean) when the true lift is
# `delta` points on every task. Baseline pass probabilities per task are spread,
# because the task set mixes easy and hard tasks; a lift is clipped at 100%.
# The second block simulates requirement coverage with six requirements per task
# met independently, which is optimistic: requirements of one attempt fail
# together more often than that, so real intervals will be wider.
#
# These are assumptions, not measurements. The pilot replaces them.
import itertools
import random
import statistics as st

random.seed(658)
T_CRIT = {5: 2.571, 7: 2.365, 9: 2.262}  # two-sided 95%, df = N - 1
MIXED = [0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2]       # mean 55%
STRONG = [0.95, 0.9, 0.9, 0.85, 0.8, 0.7, 0.6, 0.5]    # mean 78%: a strong plain agent
COVERAGE = [0.95, 0.9, 0.85, 0.8, 0.75, 0.7, 0.6, 0.5]
DELTAS = (0.0, 0.15, 0.25, 0.35, 0.45)


def differences(n, k, delta, base, reqs=None):
    out = []
    for t in range(n):
        pa = base[t % len(base)]
        pc = min(1.0, max(0.0, pa + delta))
        if reqs is None:
            a = sum(random.random() < pa for _ in range(k)) / k
            c = sum(random.random() < pc for _ in range(k)) / k
        else:
            a = sum(sum(random.random() < pa for _ in range(reqs)) / reqs for _ in range(k)) / k
            c = sum(sum(random.random() < pc for _ in range(reqs)) / reqs for _ in range(k)) / k
        out.append(c - a)
    return out


def sign_flip_p(d):
    obs = abs(sum(d))
    hits = total = 0
    for signs in itertools.product((1, -1), repeat=len(d)):
        total += 1
        if abs(sum(s * x for s, x in zip(signs, d))) >= obs - 1e-12:
            hits += 1
    return hits / total


def simulate(n, k, delta, base, reqs=None, sims=3000, with_test=False):
    t_hits = p_hits = 0
    widths = []
    for _ in range(sims):
        d = differences(n, k, delta, base, reqs)
        mean, sd = st.mean(d), st.stdev(d)
        half = T_CRIT[n - 1] * sd / n ** 0.5
        widths.append(half)
        if sd > 0 and mean - half > 0:
            t_hits += 1
        if with_test and mean > 0 and sign_flip_p(d) < 0.05:
            p_hits += 1
    return t_hits / sims, p_hits / sims, st.mean(widths)


def main():
    print("Pass rate (one pass or fail per attempt)")
    print("columns: true lift in points -> chance the 95% interval excludes zero")
    for name, base in (("mixed baseline, mean 55%", MIXED), ("strong baseline, mean 78%", STRONG)):
        for n, k in ((6, 3), (8, 3), (8, 5), (10, 5)):
            cells = []
            width = 0.0
            for delta in DELTAS:
                power, _, width = simulate(n, k, delta, base)
                cells.append(f"{int(delta * 100):>2}: {power:.2f}")
            print(f"  {name}; {n} tasks x {k} attempts; interval about +/-{width * 100:.0f} points | " + " | ".join(cells))
    print()
    print("The same, by the exact sign-flip test (8 tasks x 3 attempts, mixed baseline)")
    cells = []
    for delta in DELTAS:
        _, power, _ = simulate(8, 3, delta, MIXED, sims=1000, with_test=True)
        cells.append(f"{int(delta * 100):>2}: {power:.2f}")
    print("  " + " | ".join(cells))
    print()
    print("Requirement coverage (six requirements per task, met independently: optimistic)")
    for n, k in ((8, 3), (8, 5)):
        cells = []
        width = 0.0
        for delta in (0.0, 0.05, 0.10, 0.15, 0.20):
            power, _, width = simulate(n, k, delta, COVERAGE, reqs=6)
            cells.append(f"{int(delta * 100):>2}: {power:.2f}")
        print(f"  {n} tasks x {k} attempts; interval about +/-{width * 100:.0f} points | " + " | ".join(cells))
    print()
    compare_sizes()


def spread(low, high, n):
    return [low + (high - low) * i / (n - 1) for i in range(n)]


def compare_sizes(sims=4000):
    # More tasks or more attempts? The blocks above give every task the same true
    # lift, which favours more attempts: real lifts differ between tasks, and only
    # more tasks average that out. Here the lift of each task is drawn around
    # `delta` with a standard deviation of `sd`, and the baselines are spread
    # evenly over the same range for every N, so the sets are equally hard.
    print("More tasks or more attempts (power at the given mean lift, by how much the lift differs between tasks)")
    designs = ((8, 3), (10, 3), (8, 5), (10, 5))
    for label, low, high, reqs, deltas in (
        ("pass rate", 0.2, 0.9, None, (0.25, 0.35, 0.45)),
        ("coverage", 0.5, 0.95, 6, (0.10, 0.15, 0.20)),
    ):
        for sd in (0.0, 0.10, 0.20):
            for n, k in designs:
                base = spread(low, high, n)
                cells = []
                for delta in deltas:
                    hits = 0
                    widths = []
                    for _ in range(sims):
                        d = []
                        for pa in base:
                            lift = random.gauss(delta, sd)
                            d += differences(1, k, lift, [pa], reqs)
                        half = T_CRIT[n - 1] * st.stdev(d) / n ** 0.5
                        widths.append(half)
                        hits += st.stdev(d) > 0 and st.mean(d) - half > 0
                    cells.append(f"{round(delta * 100):>2}: {hits / sims:.2f} (+/-{st.mean(widths) * 100:.0f})")
                print(f"  {label}; lift varies by {round(sd * 100):>2} points; {n:>2} tasks x {k} = {n * k * 2:>3} attempts in two arms | " + " | ".join(cells))


if __name__ == "__main__":
    main()
