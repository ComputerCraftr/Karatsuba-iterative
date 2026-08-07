import pytest

from karatsuba import MemoCache, canonical_pair


def test_canonical_pair() -> None:
    assert canonical_pair(10, 20) == (10, 20)
    assert canonical_pair(20, 10) == (10, 20)
    assert canonical_pair(-10, -20) == (-20, -10)


def test_memo_cache_basic() -> None:
    cache = MemoCache(cutoff_bits=16)
    assert len(cache) == 0

    x, y, prod, cw = 12345, 67890, 12345 * 67890, 4
    entry = cache.insert(x, y, prod, cw)
    assert len(cache) == 1
    assert entry.product == prod
    assert entry.recompute_work == cw

    retrieved = cache.get(x, y)
    assert retrieved is entry
    assert cache.exec_hits == 1
    assert cache.weighted_work_avoided == cw

    retrieved_swapped = cache.get(y, x)
    assert retrieved_swapped is entry
    assert cache.exec_hits == 2
    assert cache.weighted_work_avoided == 2 * cw


def test_memo_cache_peek() -> None:
    cache = MemoCache(cutoff_bits=16)
    x, y, prod, cw = 111, 222, 111 * 222, 2
    cache.insert(x, y, prod, cw)

    entry = cache.peek(x, y)
    assert entry is not None
    assert entry.product == prod
    assert cache.exec_hits == 0
    assert cache.weighted_work_avoided == 0
    assert entry.exec_hits == 0


def test_plan_probe_separation() -> None:
    cache = MemoCache(cutoff_bits=16)
    x, y, prod, cw = 333, 444, 333 * 444, 3
    entry = cache.insert(x, y, prod, cw)

    plan_entry = cache.get(x, y, is_plan_probe=True)
    assert plan_entry is entry
    assert cache.plan_hits == 1
    assert cache.exec_hits == 0
    assert entry.plan_hits == 1
    assert entry.exec_hits == 0
    assert cache.weighted_work_avoided == 0


def test_duplicate_insertion_assertion() -> None:
    cache = MemoCache(cutoff_bits=16)
    x, y = 555, 666
    cache.insert(x, y, 100, 10)

    with pytest.raises(AssertionError, match="Product mismatch"):
        cache.insert(x, y, 101, 10)

    with pytest.raises(AssertionError, match="Recompute work mismatch"):
        cache.insert(x, y, 100, 11)


def test_lifecycle_methods() -> None:
    cache = MemoCache(cutoff_bits=16)
    cache.insert(1, 2, 2, 1)
    cache.get(1, 2)
    cache.reset_metrics()
    assert cache.exec_hits == 0
    assert cache.weighted_work_avoided == 0
    assert len(cache) == 1

    cache.clear_entries()
    assert len(cache) == 0
