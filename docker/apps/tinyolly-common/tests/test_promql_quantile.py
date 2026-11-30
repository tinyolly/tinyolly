import math

import pytest

from tinyolly_common.promql.quantile import bucket_quantile

INF = math.inf
B = [(0.1, 10.0), (0.5, 30.0), (1.0, 40.0), (INF, 40.0)]


@pytest.mark.parametrize("q,expected", [
    (0.5, 0.1 + 0.4 * (20 - 10) / 20),   # rank 20 inside (0.1, 0.5]
    (0.25, 0.1),                          # rank 10 is exactly the first bucket
    (0.125, 0.05),                        # first bucket starts at 0
    (1.0, 1.0),
    (0.9, 0.5 + 0.5 * (36 - 30) / 10),
])
def test_interpolation(q, expected):
    assert bucket_quantile(q, B) == pytest.approx(expected)


def test_unsorted_input():
    assert bucket_quantile(0.5, B[::-1]) == pytest.approx(0.3)


def test_rank_in_inf_bucket_returns_highest_finite_bound():
    assert bucket_quantile(0.99, [(1.0, 1.0), (2.0, 2.0), (INF, 10.0)]) == 2.0


def test_non_positive_first_bound_is_returned_as_is():
    assert bucket_quantile(0.1, [(-1.0, 5.0), (INF, 10.0)]) == -1.0
    assert bucket_quantile(0.0, [(0.0, 5.0), (INF, 10.0)]) == 0.0


def test_small_non_monotonic_counts_are_repaired():
    assert bucket_quantile(1.0, [(1.0, 5.0), (2.0, 4.9999999), (INF, 5.0)]) == pytest.approx(1.0)


@pytest.mark.parametrize("buckets", [
    [],
    [(INF, 5.0)],                       # fewer than two buckets
    [(1.0, 5.0), (2.0, 6.0)],           # no +Inf bucket
    [(1.0, 0.0), (INF, 0.0)],           # empty histogram
    [(1.0, math.nan), (INF, math.nan)],
])
def test_nan_cases(buckets):
    assert math.isnan(bucket_quantile(0.5, buckets))


def test_q_out_of_range():
    assert bucket_quantile(-0.1, B) == -INF
    assert bucket_quantile(1.1, B) == INF
    assert math.isnan(bucket_quantile(math.nan, B))


def test_input_is_not_modified():
    data = B[::-1]
    bucket_quantile(0.5, data)
    assert data == B[::-1]


def test_q_zero_with_an_empty_first_bucket():
    assert math.isnan(bucket_quantile(0.0, [(1.0, 0.0), (2.0, 5.0), (INF, 5.0)]))


def test_float_noise_between_buckets_is_ignored():
    noisy = [(0.5, 1.0), (1.0, 1.0 + 1e-15), (2.0, 10.0), (INF, 10.0)]
    assert bucket_quantile(0.1, noisy) == 0.5
