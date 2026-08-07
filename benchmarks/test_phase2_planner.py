from typing import Any

import pytest

import karatsuba
from adaptive_karatsuba import adaptive_karatsuba_multiply_iterative
from benchmarks import workload_generators
from memo_cache import MemoCache
from memo_karatsuba import memo_karatsuba_multiply_iterative
from multiply_cost import karatsuba_cold_work
from planner import OneLevelPlanner, PlannerCacheSynopsis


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
            karatsuba.karatsuba_multiply_iterative(a, b, cutoff_bits=16)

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


def test_benchmark_mode3_adaptive_split_memo_karatsuba(
    benchmark: Any,
    off_midpoint_lsb_dataset: tuple[tuple[int, int], list[tuple[int, int]]],
) -> None:
    (cx, cy), pairs = off_midpoint_lsb_dataset
    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)
    cache = MemoCache(cutoff_bits=16)

    def setup_adaptive_memo() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        cache.insert(cx, cy, cx * cy, cw_block)
        synopsis = PlannerCacheSynopsis.build_from_cache(cache)
        planner = OneLevelPlanner()
        return (), {"planner": planner, "synopsis": synopsis}

    def run_adaptive_memo(
        planner: OneLevelPlanner, synopsis: PlannerCacheSynopsis
    ) -> None:
        for a, b in pairs:
            adaptive_karatsuba_multiply_iterative(
                a, b, cache, planner=planner, synopsis=synopsis
            )

    benchmark.pedantic(
        run_adaptive_memo, setup=setup_adaptive_memo, rounds=5, iterations=1
    )


def test_phase2_planner_metrics_decomposition() -> None:
    (cx, cy), pairs = workload_generators.generate_workload_off_midpoint_lsb(
        count=1, total_bits=1536, cached_bits=512, seed=100
    )
    a, b = pairs[0]

    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)

    # 1. Baseline fixed-tree cold work W_fixed
    w_fixed = karatsuba_cold_work(a, b, cutoff_bits=16)

    # 2. Fixed-tree memo execution
    cache_fixed = MemoCache(cutoff_bits=16)
    cache_fixed.insert(cx, cy, cx * cy, cw_block)
    st_fixed = karatsuba.KaratsubaStats()
    res_fixed = memo_karatsuba_multiply_iterative(a, b, cache_fixed, st_fixed)

    w_avoided_fixed = cache_fixed.weighted_work_avoided
    w_fixed_memo = st_fixed.base_limb_products

    # 3. Adaptive planner execution
    cache_adapt = MemoCache(cutoff_bits=16)
    cache_adapt.insert(cx, cy, cx * cy, cw_block)
    synopsis = PlannerCacheSynopsis.build_from_cache(cache_adapt)
    planner = OneLevelPlanner()

    st_adapt = karatsuba.KaratsubaStats()
    res_adapt = adaptive_karatsuba_multiply_iterative(
        a, b, cache_adapt, st_adapt, planner=planner, synopsis=synopsis
    )

    assert res_fixed == res_adapt == a * b

    # Use non-mutating peek() to inspect entry without adding root cold work to weighted_work_avoided!
    entry_adapt = cache_adapt.peek(a, b)
    assert entry_adapt is not None
    w_plan = entry_adapt.recompute_work
    w_actual = st_adapt.base_limb_products
    w_avoided_adapt = cache_adapt.weighted_work_avoided

    delta_geometry = w_plan - w_fixed
    delta_extra_hit = w_avoided_adapt - w_avoided_fixed
    net_adaptive_gain = w_fixed_memo - w_actual

    # Core Phase 2 identities
    assert w_plan == w_actual + w_avoided_adapt
    assert net_adaptive_gain == delta_extra_hit - delta_geometry
    assert (
        net_adaptive_gain > 0
    )  # Adaptive planner wins on off-midpoint 1536/512 workload!
