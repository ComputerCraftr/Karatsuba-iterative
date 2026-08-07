import pytest

from memo_cache import MemoCache, canonical_pair


def test_canonical_pair() -> None:
    assert canonical_pair(10, 20) == (10, 20)
    assert canonical_pair(20, 10) == (10, 20)
    assert canonical_pair(15, 15) == (15, 15)


def test_memo_cache_basic() -> None:
    cache = MemoCache(cutoff_bits=16)
    assert cache.get(100, 200) is None
    assert cache.exec_probes == 1
    assert cache.exec_hits == 0

    entry = cache.insert(100, 200, 20000, recompute_work=1)
    assert entry.product == 20000
    assert entry.recompute_work == 1
    assert cache.total_retained_bytes > 0

    got = cache.get(200, 100)
    assert got is not None
    assert got.product == 20000
    assert cache.exec_hits == 1
    assert cache.weighted_work_avoided == 1


def test_memo_cache_peek() -> None:
    cache = MemoCache(cutoff_bits=16)
    cache.insert(100, 200, 20000, recompute_work=1)
    epoch_before = cache.access_epoch
    probes_before = cache.exec_probes

    # Non-mutating peek
    entry = cache.peek(200, 100)
    assert entry is not None
    assert entry.product == 20000
    assert cache.access_epoch == epoch_before
    assert cache.exec_probes == probes_before
    assert entry.exec_hits == 0


def test_plan_probe_separation() -> None:
    cache = MemoCache(cutoff_bits=16)
    cache.insert(100, 200, 20000, recompute_work=1)

    plan_entry = cache.get(100, 200, is_plan_probe=True)
    assert plan_entry is not None
    assert cache.plan_probes == 1
    assert cache.plan_hits == 1
    assert cache.exec_probes == 0
    assert cache.exec_hits == 0
    assert plan_entry.plan_hits == 1
    assert plan_entry.exec_hits == 0
    assert plan_entry.hits == 0  # hits property alias for exec_hits


def test_duplicate_insertion_assertion() -> None:
    cache = MemoCache(cutoff_bits=16)
    cache.insert(100, 200, 20000, recompute_work=1)

    # Re-inserting identical product and recompute_work succeeds
    cache.insert(200, 100, 20000, recompute_work=1)

    # Re-inserting mismatched product or recompute_work raises AssertionError
    with pytest.raises(AssertionError, match="Product mismatch"):
        cache.insert(100, 200, 99999, recompute_work=1)

    with pytest.raises(AssertionError, match="Recompute work mismatch"):
        cache.insert(100, 200, 20000, recompute_work=99)


def test_lifecycle_methods() -> None:
    cache = MemoCache(cutoff_bits=16)
    cache.insert(10, 20, 200, 1)
    cache.get(10, 20)
    assert cache.exec_probes == 1
    assert cache.exec_hits == 1
    assert cache.access_epoch > 0

    epoch_before = cache.access_epoch
    cache.reset_metrics()
    assert cache.exec_probes == 0
    assert cache.exec_hits == 0
    assert len(cache) == 1
    assert cache.access_epoch == epoch_before

    cache.clear_entries()
    assert len(cache) == 0
    assert cache.total_retained_bytes == 0
    assert cache.access_epoch == epoch_before

    cache.insert(30, 40, 1200, 2)
    cache.reset_all()
    assert len(cache) == 0
    assert cache.exec_probes == 0
    assert cache.access_epoch == 0
