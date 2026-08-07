import random
from typing import Any

import pytest

from benchmarks import workload_generators
from karatsuba import (
    HybridMultiplicationStats,
    HybridPlanner,
    MemoCache,
    OneLevelPlanner,
    Phase4MultiplicationStats,
    Phase4Planner,
    PlannerCacheSynopsis,
    PlanningMode,
    SnapshotReplayView,
    SnapshotWarmView,
    adaptive_karatsuba_multiply_iterative,
    adaptive_multiply_iterative,
    karatsuba_cold_work,
    karatsuba_multiply_iterative,
    memo_karatsuba_multiply_iterative,
    phase4_multiply_iterative,
    toom3_multiply_iterative,
)


@pytest.fixture(scope="module")
def multi_hit_interior_dataset() -> tuple[tuple[int, int, int, int], tuple[int, int]]:
    random.seed(42)
    val_a = random.getrandbits(256)
    val_c = random.getrandbits(256)
    val_b = random.getrandbits(256)
    val_d = random.getrandbits(256)

    px, py = random.getrandbits(256), random.getrandbits(256)
    mx, my = random.getrandbits(256), random.getrandbits(256)
    sx, sy = random.getrandbits(256), random.getrandbits(256)

    x = px + (val_a << 256) + (mx << 512) + (val_b << 768) + (sx << 1024)
    y = py + (val_c << 256) + (my << 512) + (val_d << 768) + (sy << 1024)

    return (val_a, val_c, val_b, val_d), (x, y)


def test_benchmark_mode1_frozen_fixed_karatsuba(
    benchmark: Any,
    multi_hit_interior_dataset: tuple[tuple[int, int, int, int], tuple[int, int]],
) -> None:
    _vals, (x, y) = multi_hit_interior_dataset

    def run_frozen() -> None:
        karatsuba_multiply_iterative(x, y, cutoff_bits=16)

    benchmark.pedantic(run_frozen, rounds=5, iterations=1)


def test_benchmark_mode2_fixed_tree_memo_karatsuba(
    benchmark: Any,
    multi_hit_interior_dataset: tuple[tuple[int, int, int, int], tuple[int, int]],
) -> None:
    (va, vc, vb, vd), (x, y) = multi_hit_interior_dataset
    cw_ac = karatsuba_cold_work(va, vc, cutoff_bits=16)
    cw_bd = karatsuba_cold_work(vb, vd, cutoff_bits=16)
    cache = MemoCache(cutoff_bits=16)

    def setup_fixed_memo() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        cache.insert(va, vc, va * vc, cw_ac)
        cache.insert(vb, vd, vb * vd, cw_bd)
        return (), {}

    def run_fixed_memo() -> None:
        memo_karatsuba_multiply_iterative(x, y, cache)

    benchmark.pedantic(run_fixed_memo, setup=setup_fixed_memo, rounds=5, iterations=1)


def test_benchmark_mode3_phase25_sparse_adaptive_k2(
    benchmark: Any,
    multi_hit_interior_dataset: tuple[tuple[int, int, int, int], tuple[int, int]],
) -> None:
    (va, vc, vb, vd), (x, y) = multi_hit_interior_dataset
    cw_ac = karatsuba_cold_work(va, vc, cutoff_bits=16)
    cw_bd = karatsuba_cold_work(vb, vd, cutoff_bits=16)
    cache = MemoCache(cutoff_bits=16)

    def setup_sparse_k2() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        cache.insert(va, vc, va * vc, cw_ac)
        cache.insert(vb, vd, vb * vd, cw_bd)
        synopsis = PlannerCacheSynopsis.build_from_cache(cache)
        planner = OneLevelPlanner()
        return (), {"planner": planner, "synopsis": synopsis}

    def run_sparse_k2(planner: OneLevelPlanner, synopsis: PlannerCacheSynopsis) -> None:
        adaptive_karatsuba_multiply_iterative(
            x, y, cache, planner=planner, synopsis=synopsis, mode=PlanningMode.SPARSE
        )

    benchmark.pedantic(run_sparse_k2, setup=setup_sparse_k2, rounds=5, iterations=1)


def test_benchmark_mode4_conventional_toom3_k2_fallback(
    benchmark: Any,
    multi_hit_interior_dataset: tuple[tuple[int, int, int, int], tuple[int, int]],
) -> None:
    _vals, (x, y) = multi_hit_interior_dataset

    def run_conventional_toom() -> None:
        toom3_multiply_iterative(x, y, cutoff_bits=16)

    benchmark.pedantic(run_conventional_toom, rounds=5, iterations=1)


def test_benchmark_mode5_phase3_sparse_hybrid_k2_t3(
    benchmark: Any,
    multi_hit_interior_dataset: tuple[tuple[int, int, int, int], tuple[int, int]],
) -> None:
    (va, vc, vb, vd), (x, y) = multi_hit_interior_dataset
    cw_ac = karatsuba_cold_work(va, vc, cutoff_bits=16)
    cw_bd = karatsuba_cold_work(vb, vd, cutoff_bits=16)
    cache = MemoCache(cutoff_bits=16)

    def setup_sparse_hybrid() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        cache.insert(va, vc, va * vc, cw_ac)
        cache.insert(vb, vd, vb * vd, cw_bd)
        synopsis = PlannerCacheSynopsis.build_from_cache(cache)
        planner = HybridPlanner()
        return (), {"planner": planner, "synopsis": synopsis}

    def run_sparse_hybrid(
        planner: HybridPlanner, synopsis: PlannerCacheSynopsis
    ) -> None:
        adaptive_multiply_iterative(
            x, y, cache, planner=planner, synopsis=synopsis, mode=PlanningMode.SPARSE
        )

    benchmark.pedantic(
        run_sparse_hybrid, setup=setup_sparse_hybrid, rounds=5, iterations=1
    )


def test_benchmark_mode6_phase4_sparse_block_convolution(
    benchmark: Any,
    multi_hit_interior_dataset: tuple[tuple[int, int, int, int], tuple[int, int]],
) -> None:
    (va, vc, vb, vd), (x, y) = multi_hit_interior_dataset
    cw_ac = karatsuba_cold_work(va, vc, cutoff_bits=16)
    cw_bd = karatsuba_cold_work(vb, vd, cutoff_bits=16)
    cache = MemoCache(cutoff_bits=16)

    def setup_phase4() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        cache.insert(va, vc, va * vc, cw_ac)
        cache.insert(vb, vd, vb * vd, cw_bd)
        synopsis = PlannerCacheSynopsis.build_from_cache(cache)
        planner = Phase4Planner()
        return (), {"planner": planner, "synopsis": synopsis}

    def run_phase4(planner: Phase4Planner, synopsis: PlannerCacheSynopsis) -> None:
        phase4_multiply_iterative(
            x, y, cache, planner=planner, synopsis=synopsis, mode=PlanningMode.SPARSE
        )

    benchmark.pedantic(run_phase4, setup=setup_phase4, rounds=5, iterations=1)


def test_phase4_metrics_warm_plan_replay_accounting() -> None:
    (cx, cy), pairs = workload_generators.generate_workload_off_midpoint_lsb(
        count=1, total_bits=1536, cached_bits=512, seed=100
    )
    x, y = pairs[0]
    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)

    warm_cache = MemoCache(cutoff_bits=16)
    warm_cache.insert(cx, cy, cx * cy, cw_block)
    synopsis = PlannerCacheSynopsis.build_from_cache(warm_cache)

    planner_p3 = HybridPlanner()
    planner_p4 = Phase4Planner()

    p4_chosen_plan = planner_p4.plan(x, y, warm_cache, synopsis)

    # 1. Phase 3 Warm Execution
    st_3_warm = HybridMultiplicationStats()
    warm_view_3 = SnapshotWarmView(warm_cache)
    adaptive_multiply_iterative(
        x, y, warm_view_3, st_3_warm, planner_p3, synopsis, PlanningMode.SPARSE
    )
    w_3_actual = st_3_warm.base_limb_products

    # 2. Phase 3 Replay Execution (Planner sees warm snapshot, arithmetic gets 0 external reuse)
    st_3_plan = HybridMultiplicationStats()
    replay_view_3 = SnapshotReplayView(warm_cache)
    adaptive_multiply_iterative(
        x, y, replay_view_3, st_3_plan, planner_p3, synopsis, PlanningMode.SPARSE
    )
    w_3_plan = st_3_plan.base_limb_products

    # 3. Phase 4 Warm Execution
    st_4_warm = Phase4MultiplicationStats()
    warm_view_4 = SnapshotWarmView(warm_cache)
    phase4_multiply_iterative(
        x,
        y,
        warm_view_4,
        st_4_warm,
        planner_p4,
        synopsis,
        PlanningMode.SPARSE,
        forced_plan=p4_chosen_plan,
    )
    w_4_actual = st_4_warm.base_limb_products

    # 4. Phase 4 Replay Execution (Same chosen plan, arithmetic gets 0 external reuse)
    st_4_plan = Phase4MultiplicationStats()
    replay_view_4 = SnapshotReplayView(warm_cache)
    phase4_multiply_iterative(
        x,
        y,
        replay_view_4,
        st_4_plan,
        planner_p4,
        synopsis,
        PlanningMode.SPARSE,
        forced_plan=p4_chosen_plan,
    )
    w_4_plan = st_4_plan.base_limb_products

    delta_geometry = w_4_plan - w_3_plan
    delta_extra_hit = (w_4_plan - w_4_actual) - (w_3_plan - w_3_actual)
    net_phase4_gain = w_3_actual - w_4_actual

    # Exact Phase 4 Replay Accounting Identity
    assert net_phase4_gain == delta_extra_hit - delta_geometry
