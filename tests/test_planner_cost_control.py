import karatsuba
from benchmarks import workload_generators
from karatsuba import (
    KaratsubaStats,
    MemoCache,
    OneLevelPlanner,
    PlannerCacheSynopsis,
    PlanningMode,
    adaptive_karatsuba_multiply_iterative,
    karatsuba_cold_work,
)


def test_package_imports() -> None:
    assert hasattr(karatsuba, "KaratsubaStats")
    assert hasattr(karatsuba, "MemoCache")
    assert hasattr(karatsuba, "OneLevelPlanner")
    assert hasattr(karatsuba, "adaptive_karatsuba_multiply_iterative")


def test_sparse_planner_gate_and_counter_invariants() -> None:
    (cx, cy), pairs = workload_generators.generate_workload_off_midpoint_lsb(
        count=1, total_bits=1536, cached_bits=512, seed=42
    )
    a, b = pairs[0]

    cw_block = karatsuba_cold_work(cx, cy, cutoff_bits=16)

    # 1. Full Planning Mode
    cache_full = MemoCache(cutoff_bits=16)
    cache_full.insert(cx, cy, cx * cy, cw_block)
    synopsis_full = PlannerCacheSynopsis.build_from_cache(cache_full)
    planner = OneLevelPlanner()

    st_full = KaratsubaStats()
    res_full = adaptive_karatsuba_multiply_iterative(
        a,
        b,
        cache_full,
        stats=st_full,
        planner=planner,
        synopsis=synopsis_full,
        mode=PlanningMode.FULL,
    )
    assert res_full == a * b

    # Test counter invariants for FULL mode
    assert (
        st_full.planner_invocations + st_full.planner_bypasses
        == st_full.nodes_encountered
    )
    assert (
        st_full.planner_invocations
        <= st_full.nodes_eligible
        <= st_full.nodes_encountered
    )

    # 2. Sparse Planning Mode
    cache_sparse = MemoCache(cutoff_bits=16)
    cache_sparse.insert(cx, cy, cx * cy, cw_block)
    synopsis_sparse = PlannerCacheSynopsis.build_from_cache(cache_sparse)

    st_sparse = KaratsubaStats()
    res_sparse = adaptive_karatsuba_multiply_iterative(
        a,
        b,
        cache_sparse,
        stats=st_sparse,
        planner=planner,
        synopsis=synopsis_sparse,
        mode=PlanningMode.SPARSE,
    )
    assert res_sparse == a * b

    # Test counter invariants for SPARSE mode
    assert (
        st_sparse.planner_invocations + st_sparse.planner_bypasses
        == st_sparse.nodes_encountered
    )
    assert (
        st_sparse.planner_invocations
        <= st_sparse.nodes_eligible
        <= st_sparse.nodes_encountered
    )

    # Verify drastic reduction in planner invocations in SPARSE mode vs FULL mode
    assert st_sparse.planner_invocations < st_full.planner_invocations

    # Verify actual base limb products are identical or very close (pruning retention near 1.0)
    assert st_sparse.base_limb_products == st_full.base_limb_products
