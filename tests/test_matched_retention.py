"""Compare exact retention, including metadata visible to future planning."""

import pytest

from benchmarks.matched_cases import cases
from benchmarks.matched_exact import Counts, multiply
from karatsuba import (
    HybridMultiplicationStats,
    MemoCache,
    PlannerCacheSynopsis,
    adaptive_multiply_iterative,
    karatsuba_multiply_iterative,
)


def _same_cache(reference: MemoCache, actual: MemoCache) -> None:
    # Dict equality alone ignores ordering, which drives recent-width hints.
    assert actual.entries_snapshot() == reference.entries_snapshot()
    assert vars(actual) == vars(reference)
    assert PlannerCacheSynopsis.recent(actual) == PlannerCacheSynopsis.recent(reference)


@pytest.mark.parametrize("tree", ["k2", "mixed"])
@pytest.mark.parametrize("cutoff", [128, 1024])
@pytest.mark.parametrize("bits", [2048, 4096, 8192])
def test_exact_retention_and_later_reuse(tree: str, cutoff: int, bits: int) -> None:
    for case in cases(bits, 17001):
        reference = MemoCache(cutoff)
        actual = MemoCache(cutoff)
        for x, y in (case.first, case.second):
            counts = Counts()
            stats = HybridMultiplicationStats()
            assert (
                multiply(x, y, actual, tree=tree, reads=True, writes=True, counts=counts) == x * y
            )
            assert (
                adaptive_multiply_iterative(
                    x,
                    y,
                    reference,
                    stats,
                    synopsis=PlannerCacheSynopsis(()),
                    toom3_min_bits=512 if tree == "mixed" else bits + 1,
                )
                == x * y
            )
            assert counts.k2 == stats.karatsuba_nodes
            assert counts.toom == stats.toom3_nodes
            assert counts.leaves == stats.base_multiplications
            assert counts.leaf_work == stats.base_limb_products
            _same_cache(reference, actual)
        # Probe the first completed product after both calls, even if Call 2 did
        # not need it. This also covers negative and swapped canonical lookups.
        (a, b), entry = reference.entries_snapshot()[0]
        before = actual.exec_hits
        for cache in (actual, reference):
            assert adaptive_multiply_iterative(-b, a, cache) == -entry.product
        assert actual.exec_hits == before + 1
        _same_cache(reference, actual)


@pytest.mark.parametrize("cutoff", [128, 1024])
def test_k2_without_reuse_matches_fixed(cutoff: int) -> None:
    for bits in (2048, 4096, 8192):
        for case in cases(bits, 17001):
            for x, y in (case.first, case.second):
                stats = HybridMultiplicationStats()
                expected = karatsuba_multiply_iterative(x, y, cutoff, stats)
                counts = Counts()
                assert (
                    multiply(
                        x, y, MemoCache(cutoff), tree="k2", reads=False, writes=False, counts=counts
                    )
                    == expected
                )
                assert counts.k2 == stats.splits
                assert counts.leaves == stats.base_multiplications
                assert counts.leaf_work == stats.base_limb_products
                assert counts.toom == 0


@pytest.mark.parametrize("floor", [0, 256, 4096])
def test_sparse_signed_products_and_custom_admission(floor: int) -> None:
    # Include a negative evaluation, zero chunks and roots below the floor.
    base = 1 << 192
    pairs = [
        (0, -65),
        (base**2 + (base - 1) * base + 5, -(base - 2) * base**2 - base - 7),
        (-(base**3), 17),
        (base**3, -(base**2)),
    ]
    actual = MemoCache(128, min_cache_bits=floor)
    reference = MemoCache(128, min_cache_bits=floor)
    for a, b in pairs:
        for x, y in ((a, b), (b, -a)):
            assert multiply(x, y, actual, tree="mixed", reads=True, writes=True) == x * y
            assert (
                adaptive_multiply_iterative(x, y, reference, synopsis=PlannerCacheSynopsis(()))
                == x * y
            )
            _same_cache(reference, actual)
