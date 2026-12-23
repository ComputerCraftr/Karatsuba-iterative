"""Exercise bounded admission, policy isolation and cache invariants."""

import math
from copy import deepcopy

import pytest

from karatsuba import adaptive_multiply_iterative
from karatsuba.bounded_cache import BoundedMemoCache, conservative_entry_bytes

ONE_ENTRY = conservative_entry_bytes(11, 13, 143, 1)


def estimate(bx: int, by: int) -> float:
    """Provide an explicit deterministic runtime proxy in nanoseconds."""
    return float(bx * by)


def test_budget_and_planning_probe_does_not_promote() -> None:
    """A planner probe leaves the oldest probationary entry eligible for eviction."""
    cache = BoundedMemoCache(max_bytes=2 * ONE_ENTRY, estimator=estimate, min_cache_bits=0)
    cache.insert(11, 13, 143, 1)
    cache.insert(17, 19, 323, 1)
    assert cache.get(11, 13, is_plan_probe=True) is not None
    assert cache.plan_hits == 1
    assert cache.exec_hits == 0
    cache.insert(23, 29, 667, 1)
    assert cache.charged_bytes <= cache.max_bytes
    assert cache.peek(11, 13) is None
    assert cache.peek(17, 19) is not None


def test_execution_promotion_and_hot_set_turnover() -> None:
    """Execution hits promote entries, while aging lets a new hot set enter."""
    cache = BoundedMemoCache(
        max_bytes=2 * ONE_ENTRY, estimator=lambda _x, _y: 100.0, min_cache_bits=0
    )
    cache.insert(11, 13, 143, 1)
    cache.insert(17, 19, 323, 1)
    for _ in range(5):
        assert cache.get(-11, 13) is not None
    cache.insert(23, 29, 667, 1)
    assert cache.peek(11, 13) is not None
    for i in range(30):
        a, b = 101 + 2 * i, 203 + 2 * i
        cache.insert(a, b, a * b, 1)
    cache.insert(1001, 1003, 1001 * 1003, 1)
    assert cache.peek(11, 13) is None
    assert cache.charged_bytes <= cache.max_bytes


def test_admission_and_lifecycle() -> None:
    """Admission limits bypass entries and lifecycle methods preserve epoch rules."""
    cache = BoundedMemoCache(
        max_bytes=10000, estimator=estimate, min_cache_bits=8, min_work=5, max_operand_bits=12
    )
    cache.insert(1, 2, 2, 100)
    cache.insert(512, 513, 512 * 513, 4)
    cache.insert(8192, 512, 8192 * 512, 100)
    assert len(cache) == 0
    cache.insert(512, 513, 512 * 513, 5)
    assert len(cache) == 1
    assert cache.get(-513, 512) is not None
    epoch = cache.access_epoch
    cache.reset_metrics()
    assert cache.exec_hits == cache.evictions == 0
    assert cache.access_epoch == epoch
    cache.discard(513, 512)
    assert len(cache) == cache.total_retained_bytes == 0
    cache.reset_all()
    assert cache.access_epoch == 0


def test_estimator_and_exact_multiplication() -> None:
    """Estimator errors fail clearly and bounded evictions preserve products."""
    invalid = BoundedMemoCache(max_bytes=10000, estimator=lambda _x, _y: math.inf, min_cache_bits=0)
    with pytest.raises(ValueError, match="estimator"):
        invalid.insert(3, 5, 15, 1)
    cache = BoundedMemoCache(max_bytes=15000, estimator=estimate, cutoff_bits=16, min_cache_bits=0)
    x, y = (1 << 2048) + 31, (1 << 2000) + 19
    assert adaptive_multiply_iterative(-x, y, cache) == -x * y
    assert cache.charged_bytes <= cache.max_bytes


def test_charge_covers_representative_python_objects() -> None:
    """The conservative charge covers representative integer, key and entry sizes."""
    import sys  # noqa: PLC0415

    from karatsuba import MemoEntry  # noqa: PLC0415

    x, y = (1 << 2048) + 1, (1 << 2047) + 3
    value = x * y
    work = 2**200
    charge = conservative_entry_bytes(x, y, value, work)
    measured = sum(
        sys.getsizeof(item)
        for item in (x, y, value, work, (x, y), MemoEntry(value, 2049, 2048, work))
    )
    assert charge >= measured + 1024


def test_no_work_based_eviction_priority() -> None:
    """Historical work changes admission only, never the runtime estimator."""
    cache = BoundedMemoCache(
        max_bytes=2 * ONE_ENTRY, estimator=lambda _x, _y: 100.0, min_cache_bits=0
    )
    cache.insert(11, 13, 143, 999)
    cache.insert(17, 19, 323, 1)
    cache.insert(23, 29, 667, 1)
    assert cache.peek(11, 13) is None
    assert cache.peek(23, 29) is not None


def test_hot_set_can_displace_a_previously_protected_group() -> None:
    cache = BoundedMemoCache(
        max_bytes=22 * ONE_ENTRY, estimator=lambda _a, _b: 100, min_cache_bits=0
    )
    for start in (10, 60):
        hits = 0
        for _ in range(4):
            for x in range(start, start + 16):
                if cache.get(x, x + 1) is None:
                    cache.insert(x, x + 1, x * (x + 1), 1)
                else:
                    hits += 1
                assert cache.charged_bytes <= cache.max_bytes
        assert hits == 48


def test_phase4_work_survives_skipped_child_writes() -> None:
    from karatsuba import BlockSpec, execute_block_convolution  # noqa: PLC0415

    cache = BoundedMemoCache(max_bytes=10000, estimator=estimate, min_cache_bits=20, min_work=4)
    x, y = (13 << 16) + 17, (19 << 16) + 23
    blocks = (BlockSpec(0, 1), BlockSpec(1, 1))
    assert execute_block_convolution(x, y, blocks, blocks, cache) == x * y
    entry = cache.peek(x, y)
    assert entry is not None
    assert entry.recompute_work == 4
    assert len(cache) == 1
    assert cache.exec_probes == 4


def test_copied_cache_reindexes_live_entries() -> None:
    """Restored entries must own independent promotion and eviction records."""
    cache = BoundedMemoCache(max_bytes=2 * ONE_ENTRY, estimator=estimate, min_cache_bits=0)
    for x in (11, 17):
        cache.insert(x, 13, x * 13, 1)
    original = cache.get(-13, 11)
    assert original is not None
    copied = deepcopy(cache)
    restored = copied.get(11, 13)
    assert restored is not None
    assert restored is not original
    assert original.exec_hits == 1
    for x in range(19, 119):
        copied.insert(x, 13, x * 13, 1)
        copied.get(-13, x)
        assert copied.charged_bytes <= copied.max_bytes
    copied.clear_entries()
    assert copied.charged_bytes == 0
    assert cache.peek(13, 11) is original
    cache.enabled = False
    cache.discard(-13, 11)
    cache.enabled = True
    assert cache.charged_bytes == ONE_ENTRY
    assert cache.peek(11, 13) is None
