import math


def bucket_quantile(q: float, buckets: list[tuple[float, float]]) -> float:
    if math.isnan(q):
        return math.nan
    if q < 0:
        return -math.inf
    if q > 1:
        return math.inf

    if len(buckets) < 2:
        return math.nan

    sorted_buckets = sorted(buckets, key=lambda b: b[0])

    if sorted_buckets[-1][0] != math.inf:
        return math.nan

    running_max = -math.inf
    repaired: list[tuple[float, float]] = []
    for bound, count in sorted_buckets:
        # Sums of floats that should be equal differ in the last bits; that must not move a rank to another bucket.
        if not math.isclose(count, running_max, rel_tol=1e-12, abs_tol=0.0):
            running_max = max(running_max, count)
        repaired.append((bound, running_max))

    total = repaired[-1][1]
    if total == 0 or math.isnan(total):
        return math.nan

    rank = q * total

    idx = 0
    for i, (_, count) in enumerate(repaired):
        if count >= rank:
            idx = i
            break

    bound = repaired[idx][0]
    count = repaired[idx][1]

    if math.isinf(bound):
        return repaired[-2][0]

    if idx == 0 and bound <= 0:
        return bound

    if idx == 0:
        prev_bound = 0.0
        prev_count = 0.0
    else:
        prev_bound = repaired[idx - 1][0]
        prev_count = repaired[idx - 1][1]

    bucket_count = count - prev_count
    if bucket_count == 0:  # only q = 0 with an empty first bucket gets here; 0/0, as Prometheus answers
        return math.nan

    return prev_bound + (bound - prev_bound) * ((rank - prev_count) / bucket_count)  # this order: results compare with ==
