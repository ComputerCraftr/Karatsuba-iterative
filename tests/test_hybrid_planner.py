import random

from benchmarks import workload_generators
from karatsuba import (
    HybridExhaustiveOracle,
    HybridMultiplicationStats,
    HybridPlanner,
    MemoCache,
    PlanKind,
    PlannerCacheSynopsis,
    adaptive_multiply_iterative,
    adaptive_multiply_recursive,
    karatsuba_cold_work,
)


def test_hybrid_planner_selects_toom3_when_cheaper() -> None:
    # Large inputs (3072 bits) where Toom-3 3-chunk decomposition is structurally cheaper than K2
    random.seed(42)
    a = random.getrandbits(3072)
    b = random.getrandbits(3072)

    cache = MemoCache(cutoff_bits=16)
    synopsis = PlannerCacheSynopsis.build_from_cache(cache)
    planner = HybridPlanner()

    plan = planner.plan(a, b, cache, synopsis, toom3_min_bits=512)
    assert plan.kind == PlanKind.TOOM3
    assert plan.is_adaptive is True


def test_phase25_k2_regression_unaffected() -> None:
    """Confirms Phase 2.5 1536/512 fixture selects split_bits = 512 Karatsuba plan when Toom is configured above 1536 bits."""
    total_bits = 1536
    cached_bits = 512
    (cx, cy), pairs = workload_generators.generate_workload_off_midpoint_lsb(
        count=1, total_bits=total_bits, cached_bits=cached_bits, seed=42
    )
    a, b = pairs[0]

    cache = MemoCache(cutoff_bits=16)
    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)
    cache.insert(cx, cy, cx * cy, cw_block)

    synopsis = PlannerCacheSynopsis.build_from_cache(cache)
    planner = HybridPlanner()
    plan = planner.plan(a, b, cache, synopsis, toom3_min_bits=2048)

    assert plan.kind == PlanKind.KARATSUBA
    assert plan.split_bits == 512
    assert plan.is_adaptive is True


def test_hybrid_adaptive_iterative_vs_recursive_parity() -> None:
    random.seed(999)
    a = random.getrandbits(2048)
    b = random.getrandbits(2048)

    cache_it = MemoCache(cutoff_bits=16)
    cache_rec = MemoCache(cutoff_bits=16)

    st_it = HybridMultiplicationStats()
    st_rec = HybridMultiplicationStats()

    planner = HybridPlanner()

    r_it = adaptive_multiply_iterative(a, b, cache_it, st_it, planner)
    r_rec = adaptive_multiply_recursive(a, b, cache_rec, st_rec, planner)

    assert r_it == r_rec == a * b
    assert st_it.base_limb_products == st_rec.base_limb_products
    assert st_it.toom3_nodes == st_rec.toom3_nodes


def test_hybrid_exhaustive_oracle_small_input() -> None:
    a = (1 << 64) - 1
    b = (1 << 64) - 1

    cache = MemoCache(cutoff_bits=16)
    oracle = HybridExhaustiveOracle(cache, max_limbs=4)

    planner = HybridPlanner()
    synopsis = PlannerCacheSynopsis.build_from_cache(cache)
    plan = planner.plan(a, b, cache, synopsis, toom3_min_bits=16)

    optimal_cost = oracle.compute_optimal_cost(a, b)
    assert optimal_cost > 0.0
    quality = plan.estimated_residual_cost / optimal_cost
    assert quality >= 1.0
