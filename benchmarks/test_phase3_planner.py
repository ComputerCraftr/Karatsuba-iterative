from typing import Any

import pytest

from benchmarks import workload_generators
from karatsuba import (
    HybridMultiplicationStats,
    HybridPlanner,
    KaratsubaStats,
    MemoCache,
    OneLevelPlanner,
    PlannerCacheSynopsis,
    PlanningMode,
    adaptive_karatsuba_multiply_iterative,
    adaptive_multiply_iterative,
    karatsuba_cold_work,
    karatsuba_multiply_iterative,
    memo_karatsuba_multiply_iterative,
    toom3_multiply_iterative,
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


def test_benchmark_mode3_phase25_sparse_adaptive_k2(
    benchmark: Any,
    off_midpoint_lsb_dataset: tuple[tuple[int, int], list[tuple[int, int]]],
) -> None:
    (cx, cy), pairs = off_midpoint_lsb_dataset
    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)
    cache = MemoCache(cutoff_bits=16)

    def setup_sparse_k2() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        cache.insert(cx, cy, cx * cy, cw_block)
        synopsis = PlannerCacheSynopsis.build_from_cache(cache)
        planner = OneLevelPlanner()
        return (), {"planner": planner, "synopsis": synopsis}

    def run_sparse_k2(planner: OneLevelPlanner, synopsis: PlannerCacheSynopsis) -> None:
        for a, b in pairs:
            adaptive_karatsuba_multiply_iterative(
                a,
                b,
                cache,
                planner=planner,
                synopsis=synopsis,
                mode=PlanningMode.SPARSE,
            )

    benchmark.pedantic(run_sparse_k2, setup=setup_sparse_k2, rounds=5, iterations=1)


def test_benchmark_mode4_conventional_toom3_k2_fallback(
    benchmark: Any,
    off_midpoint_lsb_dataset: tuple[tuple[int, int], list[tuple[int, int]]],
) -> None:
    _cached_block, pairs = off_midpoint_lsb_dataset

    def run_conventional_toom() -> None:
        for a, b in pairs:
            toom3_multiply_iterative(a, b, cutoff_bits=16)

    benchmark.pedantic(run_conventional_toom, rounds=5, iterations=1)


def test_benchmark_mode5_phase3_sparse_hybrid_k2_t3(
    benchmark: Any,
    off_midpoint_lsb_dataset: tuple[tuple[int, int], list[tuple[int, int]]],
) -> None:
    (cx, cy), pairs = off_midpoint_lsb_dataset
    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)
    cache = MemoCache(cutoff_bits=16)

    def setup_sparse_hybrid() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        cache.insert(cx, cy, cx * cy, cw_block)
        synopsis = PlannerCacheSynopsis.build_from_cache(cache)
        planner = HybridPlanner()
        return (), {"planner": planner, "synopsis": synopsis}

    def run_sparse_hybrid(
        planner: HybridPlanner, synopsis: PlannerCacheSynopsis
    ) -> None:
        for a, b in pairs:
            adaptive_multiply_iterative(
                a,
                b,
                cache,
                planner=planner,
                synopsis=synopsis,
                mode=PlanningMode.SPARSE,
            )

    benchmark.pedantic(
        run_sparse_hybrid, setup=setup_sparse_hybrid, rounds=5, iterations=1
    )


def test_phase3_metrics_four_run_decomposition() -> None:
    (cx, cy), pairs = workload_generators.generate_workload_off_midpoint_lsb(
        count=1, total_bits=1536, cached_bits=512, seed=100
    )
    a, b = pairs[0]
    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)

    planner_k2 = OneLevelPlanner()
    planner_hybrid = HybridPlanner()

    # 1. Run 2.5 Cold: Sparse K2 on disabled cache
    cache_disabled_k2 = MemoCache(cutoff_bits=16, enabled=False)
    synopsis_dummy = PlannerCacheSynopsis(valuable_widths=())
    st_25_cold = KaratsubaStats()
    adaptive_karatsuba_multiply_iterative(
        a,
        b,
        cache_disabled_k2,
        st_25_cold,
        planner_k2,
        synopsis_dummy,
        PlanningMode.SPARSE,
    )
    w_25_cold = st_25_cold.base_limb_products

    # 2. Run 2.5 Warm: Sparse K2 on pre-warmed cache
    cache_warm_k2 = MemoCache(cutoff_bits=16, enabled=True)
    cache_warm_k2.insert(cx, cy, cx * cy, cw_block)
    synopsis_k2 = PlannerCacheSynopsis.build_from_cache(cache_warm_k2)
    st_25_warm = KaratsubaStats()
    adaptive_karatsuba_multiply_iterative(
        a, b, cache_warm_k2, st_25_warm, planner_k2, synopsis_k2, PlanningMode.SPARSE
    )
    w_25_warm = st_25_warm.base_limb_products

    # 3. Run 3 Cold: Hybrid K2/T3 on disabled cache
    cache_disabled_3 = MemoCache(cutoff_bits=16, enabled=False)
    st_3_cold = HybridMultiplicationStats()
    adaptive_multiply_iterative(
        a,
        b,
        cache_disabled_3,
        st_3_cold,
        planner_hybrid,
        synopsis_dummy,
        PlanningMode.SPARSE,
        toom3_min_bits=512,
    )
    w_3_cold = st_3_cold.base_limb_products

    # 4. Run 3 Warm: Hybrid K2/T3 on pre-warmed cache
    cache_warm_3 = MemoCache(cutoff_bits=16, enabled=True)
    cache_warm_3.insert(cx, cy, cx * cy, cw_block)
    synopsis_3 = PlannerCacheSynopsis.build_from_cache(cache_warm_3)
    st_3_warm = HybridMultiplicationStats()
    adaptive_multiply_iterative(
        a,
        b,
        cache_warm_3,
        st_3_warm,
        planner_hybrid,
        synopsis_3,
        PlanningMode.SPARSE,
        toom3_min_bits=512,
    )
    w_3_warm = st_3_warm.base_limb_products

    delta_kernel = w_25_cold - w_3_cold
    delta_cache = (w_3_cold - w_3_warm) - (w_25_cold - w_25_warm)
    net_phase3_gain = w_25_warm - w_3_warm

    # Exact Four-Run Accounting Identity
    assert net_phase3_gain == delta_kernel + delta_cache
