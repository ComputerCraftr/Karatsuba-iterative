import random

from karatsuba import (
    BlockConvolutionPlan,
    HybridMultiplicationStats,
    HybridPlanner,
    MemoCache,
    Phase4MultiplicationStats,
    Phase4Planner,
    PlannerCacheSynopsis,
    SubrangeFingerprintIndex,
    adaptive_multiply_iterative,
    karatsuba_cold_work,
    phase4_multiply_iterative,
    phase4_multiply_recursive,
)


def test_phase4_rejects_unprofitable_multi_hit_partition() -> None:
    random.seed(42)

    val_a = random.getrandbits(512)
    val_c = random.getrandbits(512)
    val_b = random.getrandbits(512)
    val_d = random.getrandbits(512)

    cache = MemoCache(cutoff_bits=16)
    cw_ac = karatsuba_cold_work(val_a, val_c, cutoff_bits=16)
    cw_bd = karatsuba_cold_work(val_b, val_d, cutoff_bits=16)

    cache.insert(val_a, val_c, val_a * val_c, cw_ac)
    cache.insert(val_b, val_d, val_b * val_d, cw_bd)

    px, py = random.getrandbits(256), random.getrandbits(256)
    mx, my = random.getrandbits(256), random.getrandbits(256)
    sx, sy = random.getrandbits(256), random.getrandbits(256)

    x = px + (val_a << 256) + (mx << 768) + (val_b << 1024) + (sx << 1536)
    y = py + (val_c << 256) + (my << 768) + (val_d << 1024) + (sy << 1536)

    planner = Phase4Planner()
    synopsis = PlannerCacheSynopsis.build_from_cache(cache)
    plan = planner.plan(x, y, cache, synopsis, toom3_min_bits=2048)

    # Planner correctly rejects 5x5 block convolution when 23 misses outweigh 2 hits
    assert not isinstance(plan, BlockConvolutionPlan)


def test_phase4_discovers_multiple_interior_subproducts() -> None:
    random.seed(123)

    # P, S, Q, T = 1 limb (16 bits) each
    val_p = random.getrandbits(16)
    val_s = random.getrandbits(16)
    val_q = random.getrandbits(16)
    val_t = random.getrandbits(16)

    # A, B, C, D = 32 limbs (512 bits) each
    val_a = random.getrandbits(512)
    val_b = random.getrandbits(512)
    val_c = random.getrandbits(512)
    val_d = random.getrandbits(512)

    cache = MemoCache(cutoff_bits=16)

    # Preload all 4 interior cross-products A*C, A*D, B*C, B*D
    for u, v in [(val_a, val_c), (val_a, val_d), (val_b, val_c), (val_b, val_d)]:
        cw = karatsuba_cold_work(u, v, cutoff_bits=16)
        cache.insert(u, v, u * v, cw)

    # Construct operands X = P(16) + A(512 << 16) + B(512 << 528) + S(16 << 1040)
    #                   Y = Q(16) + C(512 << 16) + D(512 << 528) + T(16 << 1040)
    x = val_p + (val_a << 16) + (val_b << 528) + (val_s << 1040)
    y = val_q + (val_c << 16) + (val_d << 528) + (val_t << 1040)

    index = SubrangeFingerprintIndex(cache)
    x_matches = index.discover_matches(x)
    y_matches = index.discover_matches(y)

    assert len(x_matches) >= 2
    assert len(y_matches) >= 2

    synopsis = PlannerCacheSynopsis.build_from_cache(cache)
    planner = Phase4Planner()
    plan = planner.plan(x, y, cache, synopsis, toom3_min_bits=2048)

    assert isinstance(plan, BlockConvolutionPlan)
    assert len(plan.x_block_specs) == 4
    assert len(plan.y_block_specs) == 4

    # Execute Phase 4 Sparse Block Convolution
    st_p4 = Phase4MultiplicationStats()
    res_it = phase4_multiply_iterative(x, y, cache, st_p4, planner)

    st_p4_rec = Phase4MultiplicationStats()
    res_rec = phase4_multiply_recursive(x, y, cache, st_p4_rec, planner)

    assert res_it == x * y
    assert res_rec == x * y

    assert st_p4.block_convolution_nodes == 1
    assert st_p4.total_matrix_cells == 16
    assert st_p4.externally_cached_product_nodes >= 4
    assert st_p4.newly_computed_product_nodes < 16

    # Compare actual work against Phase 3
    st_p3 = HybridMultiplicationStats()
    p3_planner = HybridPlanner()
    adaptive_multiply_iterative(x, y, cache, st_p3, p3_planner)

    assert st_p4.base_limb_products < st_p3.base_limb_products


def test_phase4_phase3_regression() -> None:
    random.seed(100)
    a = random.getrandbits(1536)
    b = random.getrandbits(1536)

    cache = MemoCache(cutoff_bits=16)
    planner = Phase4Planner()
    st = Phase4MultiplicationStats()

    res = phase4_multiply_iterative(a, b, cache, st, planner)
    assert res == a * b
