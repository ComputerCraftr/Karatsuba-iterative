import pytest

from karatsuba.buckets import FactorBuckets


def test_multiset_reuse() -> None:
    cache = FactorBuckets(capacity=1)
    assert cache.product([2, 2, -3, 1]) == -12
    assert cache.product([-3, -2, 2, 1 << 80]) == 12 << 80
    assert cache.hits == 1
    assert cache.product([2, 3]) == 6
    assert cache.product([2, 2, 3]) == 12
    assert cache.hits == 1
    assert cache.product([]) == 1
    assert cache.product([0, -1, -2]) == 0
    assert cache.product([0, 2]) == 0
    assert cache.hits == 2
    with pytest.raises(ValueError, match="negative"):
        FactorBuckets(-1)


def test_floor_boundary_and_eviction() -> None:
    # bit lengths 2 + 2 + 3 = 7, regardless of permutation or signs.
    cache = FactorBuckets(capacity=1, min_work=7)
    assert cache.product([2, 3, 5]) == 30
    assert cache.misses == 1
    assert cache.product([-5, 3, 2]) == -30
    assert cache.hits == 1
    assert cache.product([2, 3]) == 6
    assert cache.bypasses == 1
    assert cache.product([2, 3, 5]) == 30
    assert cache.hits == 2
    assert cache.product([3, 3, 5]) == 45
    assert cache.evictions == 1
    assert cache.product([2, 3, 5]) == 30
    assert cache.misses == 3
    with pytest.raises(ValueError, match="negative"):
        FactorBuckets(min_work=-1)


def test_floor_disabled_cache_and_zero() -> None:
    cache = FactorBuckets(capacity=0, min_work=0)
    assert cache.product([0, -5, 2]) == 0
    assert cache.product([0, 2, 5]) == 0
    assert cache.hits == 0
    assert cache.bypasses == 2
