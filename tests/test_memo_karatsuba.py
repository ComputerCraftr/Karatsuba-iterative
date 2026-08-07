import random

import karatsuba
from memo_cache import MemoCache
from memo_karatsuba import (
    memo_karatsuba_multiply_iterative,
    memo_karatsuba_multiply_recursive,
)


def test_memo_karatsuba_correctness_and_signed() -> None:
    random.seed(42)
    for cutoff in [16, 1024]:
        cache = MemoCache(cutoff_bits=cutoff)
        for _ in range(20):
            a = random.randint(-(10**50), 10**50)
            b = random.randint(-(10**50), 10**50)
            expected = a * b

            res_it = memo_karatsuba_multiply_iterative(a, b, cache)
            res_rec = memo_karatsuba_multiply_recursive(a, b, cache)

            assert res_it == expected
            assert res_rec == expected


def test_sign_normalization_sharing() -> None:
    cache = MemoCache(cutoff_bits=16)
    a, b = 12345678901234567890, 98765432109876543210

    # Cold run positive
    memo_karatsuba_multiply_iterative(a, b, cache)
    entries_after_first = len(cache)

    # Subsequent signed calls should hit the same magnitude entry
    res_neg1 = memo_karatsuba_multiply_iterative(-a, b, cache)
    res_neg2 = memo_karatsuba_multiply_iterative(a, -b, cache)
    res_neg3 = memo_karatsuba_multiply_iterative(-a, -b, cache)

    assert res_neg1 == -a * b
    assert res_neg2 == -a * b
    assert res_neg3 == a * b
    assert len(cache) == entries_after_first  # No new entries created!


def test_fundamental_work_identity() -> None:
    random.seed(99)
    for cutoff in [16, 1024]:
        cache = MemoCache(cutoff_bits=cutoff)
        st = karatsuba.KaratsubaStats()

        a = random.getrandbits(2048)
        b = random.getrandbits(2048)

        # Cold run
        res = memo_karatsuba_multiply_iterative(a, b, cache, st)
        entry = cache.get(a, b)
        assert entry is not None
        cold_work = entry.recompute_work

        w_actual = st.base_limb_products
        w_avoided_net = cold_work - w_actual

        assert res == a * b
        assert w_actual <= cold_work
        assert cold_work == w_actual + w_avoided_net

        # Second run (Warm whole-root hit)
        cache.reset_metrics()
        st_warm = karatsuba.KaratsubaStats()
        res_warm = memo_karatsuba_multiply_iterative(a, b, cache, st_warm)

        w_actual_warm = st_warm.base_limb_products
        w_avoided_warm = cold_work - w_actual_warm

        assert res_warm == a * b
        assert w_actual_warm == 0
        assert w_avoided_warm == cold_work
        assert st_warm.pruned_work_fraction(cold_work) == 1.0


def test_iterative_vs_recursive_memo_parity() -> None:
    random.seed(777)
    for cutoff in [16, 256, 1024]:
        a = random.getrandbits(1024)
        b = random.getrandbits(1024)

        cache_it = MemoCache(cutoff_bits=cutoff)
        cache_rec = MemoCache(cutoff_bits=cutoff)

        st_it = karatsuba.KaratsubaStats()
        st_rec = karatsuba.KaratsubaStats()

        r_it = memo_karatsuba_multiply_iterative(a, b, cache_it, st_it)
        r_rec = memo_karatsuba_multiply_recursive(a, b, cache_rec, st_rec)

        assert r_it == r_rec == a * b
        assert st_it.eval_nodes == st_rec.eval_nodes
        assert st_it.splits == st_rec.splits
        assert st_it.base_multiplications == st_rec.base_multiplications
        assert st_it.base_limb_products == st_rec.base_limb_products
        assert st_it.max_tree_depth == st_rec.max_tree_depth

        assert cache_it.exec_hits == cache_rec.exec_hits
        assert cache_it.weighted_work_avoided == cache_rec.weighted_work_avoided
        assert len(cache_it) == len(cache_rec)
