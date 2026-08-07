import random

import karatsuba
from adaptive_karatsuba import (
    adaptive_karatsuba_multiply_iterative,
    adaptive_karatsuba_multiply_recursive,
)
from benchmarks import workload_generators
from memo_cache import MemoCache
from memo_karatsuba import memo_karatsuba_multiply_iterative
from multiply_cost import karatsuba_cold_work
from planner import OneLevelPlanner, PlannerCacheSynopsis
from planner_oracle import StaticCacheExhaustiveOracle


def test_value_exact_cold_work() -> None:
    random.seed(123)
    a = random.getrandbits(1024)
    b = random.getrandbits(1024)

    memo_dict: dict[tuple[int, int], int] = {}
    cw_val = karatsuba_cold_work(a, b, cutoff_bits=16, memo=memo_dict)

    # Compare against baseline instrumented KaratsubaStats on empty cache
    st = karatsuba.KaratsubaStats()
    karatsuba.karatsuba_multiply_iterative(a, b, cutoff_bits=16, stats=st)
    assert cw_val == st.base_limb_products


def test_rejects_unprofitable_off_midpoint_hit() -> None:
    """Fixture where geometry penalty (1026) exceeds cached block work (812): midpoint 1024 must be retained."""
    total_bits = 2048
    cached_bits = 768
    (cx, cy), pairs = workload_generators.generate_workload_off_midpoint_lsb(
        count=1, total_bits=total_bits, cached_bits=cached_bits, seed=42
    )
    a, b = pairs[0]

    cache = MemoCache(cutoff_bits=16)
    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)
    cache.insert(cx, cy, cx * cy, cw_block)

    synopsis = PlannerCacheSynopsis.build_from_cache(cache)
    planner = OneLevelPlanner()
    plan = planner.plan(a, b, cache, synopsis)

    assert plan.split_bits == 1024
    assert plan.is_adaptive is False


def test_off_midpoint_lsb_planner_exposure() -> None:
    """Profitable LSB fixture (1536/512) where extra cache pruning (751) > geometry penalty (366): net gain = 385."""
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
    planner = OneLevelPlanner()
    plan = planner.plan(a, b, cache, synopsis)

    assert plan.split_bits == cached_bits
    assert plan.is_adaptive is True
    assert plan.predicted_hit_count >= 1

    # Fixed midpoint execution: no hit at root
    cache_fixed = MemoCache(cutoff_bits=16)
    cache_fixed.insert(cx, cy, cx * cy, cw_block)
    st_fixed = karatsuba.KaratsubaStats()
    res_fixed = memo_karatsuba_multiply_iterative(a, b, cache_fixed, st_fixed)

    # Adaptive execution: planner exposes off-midpoint hit!
    cache_adapt = MemoCache(cutoff_bits=16)
    cache_adapt.insert(cx, cy, cx * cy, cw_block)
    st_adapt = karatsuba.KaratsubaStats()
    res_adapt = adaptive_karatsuba_multiply_iterative(
        a, b, cache_adapt, st_adapt, planner, synopsis
    )

    assert res_fixed == res_adapt == a * b
    assert st_adapt.base_limb_products < st_fixed.base_limb_products


def test_off_midpoint_msb_planner_exposure() -> None:
    """Profitable MSB fixture (1536/512) where complement width (span - w = 1024) is selected."""
    total_bits = 1536
    cached_bits = 512
    (cx, cy), pairs = workload_generators.generate_workload_off_midpoint_msb(
        count=1, total_bits=total_bits, cached_bits=cached_bits, seed=42
    )
    a, b = pairs[0]

    cache = MemoCache(cutoff_bits=16)
    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)
    cache.insert(cx, cy, cx * cy, cw_block)

    synopsis = PlannerCacheSynopsis.build_from_cache(cache)
    planner = OneLevelPlanner()
    plan = planner.plan(a, b, cache, synopsis)

    assert plan.split_bits == total_bits - cached_bits  # 1024 bits
    assert plan.is_adaptive is True
    assert plan.predicted_hit_count >= 1

    # Fixed midpoint execution
    cache_fixed = MemoCache(cutoff_bits=16)
    cache_fixed.insert(cx, cy, cx * cy, cw_block)
    st_fixed = karatsuba.KaratsubaStats()
    res_fixed = memo_karatsuba_multiply_iterative(a, b, cache_fixed, st_fixed)

    # Adaptive execution
    cache_adapt = MemoCache(cutoff_bits=16)
    cache_adapt.insert(cx, cy, cx * cy, cw_block)
    st_adapt = karatsuba.KaratsubaStats()
    res_adapt = adaptive_karatsuba_multiply_iterative(
        a, b, cache_adapt, st_adapt, planner, synopsis
    )

    assert res_fixed == res_adapt == a * b
    assert st_adapt.base_limb_products < st_fixed.base_limb_products


def test_adaptive_work_identities_and_oracle() -> None:
    total_bits = 128  # Small size <= 8 limbs for oracle evaluation
    cached_bits = 48
    (cx, cy), pairs = workload_generators.generate_workload_off_midpoint_lsb(
        count=1, total_bits=total_bits, cached_bits=cached_bits, seed=99
    )
    a, b = pairs[0]

    cache = MemoCache(cutoff_bits=16)
    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)
    cache.insert(cx, cy, cx * cy, cw_block)

    oracle = StaticCacheExhaustiveOracle(cache)

    synopsis = PlannerCacheSynopsis.build_from_cache(cache)
    planner = OneLevelPlanner()
    plan = planner.plan(a, b, cache, synopsis)

    quality = oracle.evaluate_quality(plan.split_bits, a, b)
    assert quality >= 1.0  # Chosen plan split cost is >= optimal split cost

    st_adapt = karatsuba.KaratsubaStats()
    res_adapt = adaptive_karatsuba_multiply_iterative(
        a, b, cache, st_adapt, planner, synopsis
    )
    assert res_adapt == a * b

    # Use non-mutating peek() to read W_plan without triggering an execution hit!
    entry = cache.peek(a, b)
    assert entry is not None
    w_plan = entry.recompute_work
    w_actual = st_adapt.base_limb_products
    w_avoided = cache.weighted_work_avoided

    # Invariant: W_plan = W_actual + W_avoided
    assert w_plan == w_actual + w_avoided


def test_adaptive_iterative_vs_recursive_parity() -> None:
    random.seed(555)
    a = random.getrandbits(1024)
    b = random.getrandbits(1024)

    cache_it = MemoCache(cutoff_bits=16)
    cache_rec = MemoCache(cutoff_bits=16)

    st_it = karatsuba.KaratsubaStats()
    st_rec = karatsuba.KaratsubaStats()

    planner = OneLevelPlanner()

    r_it = adaptive_karatsuba_multiply_iterative(a, b, cache_it, st_it, planner)
    r_rec = adaptive_karatsuba_multiply_recursive(a, b, cache_rec, st_rec, planner)

    assert r_it == r_rec == a * b
    assert st_it.base_limb_products == st_rec.base_limb_products
    assert st_it.splits == st_rec.splits
