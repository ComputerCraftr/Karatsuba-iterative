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
