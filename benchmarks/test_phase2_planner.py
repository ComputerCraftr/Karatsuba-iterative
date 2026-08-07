from typing import Any

import pytest

from benchmarks import workload_generators
from karatsuba import (
    KaratsubaStats,
    MemoCache,
    OneLevelPlanner,
    PlannerCacheSynopsis,
    PlanningMode,
    adaptive_karatsuba_multiply_iterative,
    karatsuba_cold_work,
    karatsuba_multiply_iterative,
    memo_karatsuba_multiply_iterative,
)


@pytest.fixture(scope="module")
def off_midpoint_lsb_dataset() -> tuple[tuple[int, int], list[tuple[int, int]]]:
    return workload_generators.generate_workload_off_midpoint_lsb(
        count=5, total_bits=1536, cached_bits=512, seed=42
    )


def test_benchmark_mode1_frozen_fixed_karatsuba(
    benchmark: Any,
    off_midpoint_lsb_dataset: tuple[tuple[int, int], list[tuple[int, int]]],
) -> None:
    _cached_block, pairs = off_midpoint_lsb_dataset

    def run_frozen() -> None:
        for a, b in pairs:
            karatsuba_multiply_iterative(a, b, cutoff_bits=16)

    benchmark.pedantic(run_frozen, rounds=5, iterations=1)


def test_benchmark_mode2_fixed_tree_memo_karatsuba(
    benchmark: Any,
    off_midpoint_lsb_dataset: tuple[tuple[int, int], list[tuple[int, int]]],
) -> None:
    (cx, cy), pairs = off_midpoint_lsb_dataset
    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)
    cache = MemoCache(cutoff_bits=16)

    def setup_fixed_memo() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        cache.insert(cx, cy, cx * cy, cw_block)
        return (), {}

    def run_fixed_memo() -> None:
        for a, b in pairs:
            memo_karatsuba_multiply_iterative(a, b, cache)

    benchmark.pedantic(run_fixed_memo, setup=setup_fixed_memo, rounds=5, iterations=1)


def test_benchmark_mode3_adaptive_full_planner_memo_karatsuba(
    benchmark: Any,
    off_midpoint_lsb_dataset: tuple[tuple[int, int], list[tuple[int, int]]],
) -> None:
    (cx, cy), pairs = off_midpoint_lsb_dataset
    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)
    cache = MemoCache(cutoff_bits=16)

    def setup_full_memo() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        cache.insert(cx, cy, cx * cy, cw_block)
        synopsis = PlannerCacheSynopsis.build_from_cache(cache)
        planner = OneLevelPlanner()
        return (), {"planner": planner, "synopsis": synopsis}

    def run_full_memo(planner: OneLevelPlanner, synopsis: PlannerCacheSynopsis) -> None:
        for a, b in pairs:
            adaptive_karatsuba_multiply_iterative(
                a, b, cache, planner=planner, synopsis=synopsis, mode=PlanningMode.FULL
            )

    benchmark.pedantic(run_full_memo, setup=setup_full_memo, rounds=5, iterations=1)


def test_benchmark_mode4_adaptive_sparse_planner_memo_karatsuba(
    benchmark: Any,
    off_midpoint_lsb_dataset: tuple[tuple[int, int], list[tuple[int, int]]],
) -> None:
    (cx, cy), pairs = off_midpoint_lsb_dataset
    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)
    cache = MemoCache(cutoff_bits=16)

    def setup_sparse_memo() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        cache.insert(cx, cy, cx * cy, cw_block)
        synopsis = PlannerCacheSynopsis.build_from_cache(cache)
        planner = OneLevelPlanner()
        return (), {"planner": planner, "synopsis": synopsis}

    def run_sparse_memo(
        planner: OneLevelPlanner, synopsis: PlannerCacheSynopsis
    ) -> None:
        for a, b in pairs:
            adaptive_karatsuba_multiply_iterative(
                a,
                b,
                cache,
                planner=planner,
                synopsis=synopsis,
                mode=PlanningMode.SPARSE,
            )

    benchmark.pedantic(run_sparse_memo, setup=setup_sparse_memo, rounds=5, iterations=1)


def test_phase2_planner_metrics_decomposition() -> None:
    (cx, cy), pairs = workload_generators.generate_workload_off_midpoint_lsb(
        count=1, total_bits=1536, cached_bits=512, seed=100
    )
    a, b = pairs[0]

    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)

    # 1. Fixed-tree memo execution
    cache_fixed = MemoCache(cutoff_bits=16)
    cache_fixed.insert(cx, cy, cx * cy, cw_block)
    st_fixed = KaratsubaStats()
    memo_karatsuba_multiply_iterative(a, b, cache_fixed, st_fixed)

    w_fixed_memo = st_fixed.base_limb_products

    # 2. Adaptive Full Planner execution
    cache_full = MemoCache(cutoff_bits=16)
    cache_full.insert(cx, cy, cx * cy, cw_block)
    synopsis_full = PlannerCacheSynopsis.build_from_cache(cache_full)
    planner = OneLevelPlanner()

    st_full = KaratsubaStats()
    res_full = adaptive_karatsuba_multiply_iterative(
        a,
        b,
        cache_full,
        st_full,
        planner=planner,
        synopsis=synopsis_full,
        mode=PlanningMode.FULL,
    )

    # 3. Adaptive Sparse Planner execution
    cache_sparse = MemoCache(cutoff_bits=16)
    cache_sparse.insert(cx, cy, cx * cy, cw_block)
    synopsis_sparse = PlannerCacheSynopsis.build_from_cache(cache_sparse)

    st_sparse = KaratsubaStats()
    res_sparse = adaptive_karatsuba_multiply_iterative(
        a,
        b,
        cache_sparse,
        st_sparse,
        planner=planner,
        synopsis=synopsis_sparse,
        mode=PlanningMode.SPARSE,
    )

    assert res_full == res_sparse == a * b

    w_actual_full = st_full.base_limb_products
    w_actual_sparse = st_sparse.base_limb_products

    i_full = st_full.planner_invocations
    i_sparse = st_sparse.planner_invocations

    invocation_reduction = 1.0 - (i_sparse / i_full) if i_full > 0 else 0.0

    net_saved_full = w_fixed_memo - w_actual_full
    net_saved_sparse = w_fixed_memo - w_actual_sparse

    pruning_retention = (
        (net_saved_sparse / net_saved_full) if net_saved_full > 0 else 1.0
    )

    # Key Phase 2.5 Success Criteria
    assert invocation_reduction > 0.5  # Drastic reduction in planner calls
    assert (
        pruning_retention >= 0.95
    )  # Retains >= 95% of Phase 2 structural pruning benefit
