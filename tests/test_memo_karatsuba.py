import random

from karatsuba import (
    KaratsubaStats,
    MemoCache,
    karatsuba_cold_work,
    memo_karatsuba_multiply_iterative,
    memo_karatsuba_multiply_recursive,
)


def test_memo_karatsuba_correctness_and_signed() -> None:
    random.seed(42)
    cache = MemoCache(cutoff_bits=16)

    for _ in range(20):
        a = random.randint(-(10**6), 10**6)
        b = random.randint(-(10**6), 10**6)
        expected = a * b

        res_it = memo_karatsuba_multiply_iterative(a, b, cache)
        res_rec = memo_karatsuba_multiply_recursive(a, b, cache)

        assert res_it == expected
        assert res_rec == expected


def test_sign_normalization_sharing() -> None:
    cache = MemoCache(cutoff_bits=16)
    a, b = 123456789, 987654321

    memo_karatsuba_multiply_iterative(a, b, cache)
    assert len(cache) > 0
    hits_before = cache.exec_hits

    memo_karatsuba_multiply_iterative(-a, b, cache)
    assert cache.exec_hits > hits_before

    memo_karatsuba_multiply_iterative(a, -b, cache)
    memo_karatsuba_multiply_iterative(-a, -b, cache)
    assert cache.exec_hits > hits_before + 1


def test_fundamental_work_identity() -> None:
    random.seed(100)
    a = random.getrandbits(1024)
    b = random.getrandbits(1024)

    cutoff = 16

    # 1. Pure cold work calculation parity (plain vs helper memoized)
    cold_plain = karatsuba_cold_work(a, b, cutoff_bits=cutoff, memo=None)
    cold_memoized = karatsuba_cold_work(a, b, cutoff_bits=cutoff, memo={})
    assert cold_plain == cold_memoized

    # 2. Execution on initially empty cache (with internal self-warming memoization)
    cache = MemoCache(cutoff_bits=cutoff)
    st = KaratsubaStats()
    res = memo_karatsuba_multiply_iterative(a, b, cache, st)
    assert res == a * b

    entry_root = cache.peek(a, b)
    assert entry_root is not None

    # Recompute work stored on root equals pure cold work (1223)
    assert cold_plain == entry_root.recompute_work

    # Fundamental Invariant for Run 1: W_cold = W_actual + W_avoided (1223 = 1053 + 170)
    assert (
        entry_root.recompute_work == st.base_limb_products + cache.weighted_work_avoided
    )
    assert st.base_limb_products == 1053
    assert cache.weighted_work_avoided == 170

    # 3. Whole-Root Hit Execution (Run 2 on pre-warmed cache)
    cache_root = MemoCache(cutoff_bits=cutoff)
    st1 = KaratsubaStats()
    memo_karatsuba_multiply_iterative(a, b, cache_root, st1)

    # Reset execution metrics before whole-root hit run to measure Run 2 independently
    cache_root.reset_metrics()
    st2 = KaratsubaStats()
    res2 = memo_karatsuba_multiply_iterative(a, b, cache_root, st2)

    assert res2 == a * b
    assert st2.base_limb_products == 0  # 0 base limb products executed
    assert (
        cache_root.weighted_work_avoided == cold_plain
    )  # Whole root work avoided equals W_cold (1223)
    assert st2.pruned_work_fraction(cold_plain) == 1.0  # 100% pruning


def test_iterative_vs_recursive_memo_parity() -> None:
    random.seed(2026)
    a = random.getrandbits(2048)
    b = random.getrandbits(2048)

    cache_it = MemoCache(cutoff_bits=16)
    st_it = KaratsubaStats()
    r_it = memo_karatsuba_multiply_iterative(a, b, cache_it, st_it)

    cache_rec = MemoCache(cutoff_bits=16)
    st_rec = KaratsubaStats()
    r_rec = memo_karatsuba_multiply_recursive(a, b, cache_rec, st_rec)

    assert r_it == r_rec == a * b
    assert st_it.base_limb_products == st_rec.base_limb_products
    assert cache_it.weighted_work_avoided == cache_rec.weighted_work_avoided
