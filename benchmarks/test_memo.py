from typing import Any

import pytest

import karatsuba
from benchmarks import workload_generators
from memo_cache import MemoCache
from memo_karatsuba import memo_karatsuba_multiply_iterative


@pytest.fixture(scope="module")
def workload_pairs_2048() -> list[tuple[int, int]]:
    return workload_generators.generate_workload_a_independent_random(
        count=10, bit_len=2048, seed=42
    )


@pytest.fixture(scope="module")
def aligned_low_pairs_2048() -> list[tuple[int, int]]:
    return workload_generators.generate_workload_d_aligned_low_subtree(
        count=10, total_bits=2048, fixed_bits=512, seed=42
    )


def test_benchmark_memo_cold_16bit(
    benchmark: Any, workload_pairs_2048: list[tuple[int, int]]
) -> None:
    cache = MemoCache(cutoff_bits=16)

    def run_cold() -> None:
        for a, b in workload_pairs_2048:
            memo_karatsuba_multiply_iterative(a, b, cache)

    def setup_cold() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        return (), {}

    benchmark.pedantic(run_cold, setup=setup_cold, rounds=5, iterations=1)


def test_benchmark_memo_warm_16bit(
    benchmark: Any, workload_pairs_2048: list[tuple[int, int]]
) -> None:
    cache = MemoCache(cutoff_bits=16)

    def run_warm() -> None:
        for a, b in workload_pairs_2048:
            memo_karatsuba_multiply_iterative(a, b, cache)

    def setup_warm() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        for a, b in workload_pairs_2048:
            memo_karatsuba_multiply_iterative(a, b, cache)
        cache.reset_metrics()
        return (), {}

    benchmark.pedantic(run_warm, setup=setup_warm, rounds=5, iterations=1)


def test_benchmark_memo_cold_1024bit(
    benchmark: Any, workload_pairs_2048: list[tuple[int, int]]
) -> None:
    cache = MemoCache(cutoff_bits=1024)

    def run_cold() -> None:
        for a, b in workload_pairs_2048:
            memo_karatsuba_multiply_iterative(a, b, cache)

    def setup_cold() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        return (), {}

    benchmark.pedantic(run_cold, setup=setup_cold, rounds=5, iterations=1)


def test_benchmark_memo_warm_1024bit(
    benchmark: Any, workload_pairs_2048: list[tuple[int, int]]
) -> None:
    cache = MemoCache(cutoff_bits=1024)

    def run_warm() -> None:
        for a, b in workload_pairs_2048:
            memo_karatsuba_multiply_iterative(a, b, cache)

    def setup_warm() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        for a, b in workload_pairs_2048:
            memo_karatsuba_multiply_iterative(a, b, cache)
        cache.reset_metrics()
        return (), {}

    benchmark.pedantic(run_warm, setup=setup_warm, rounds=5, iterations=1)


def test_benchmark_memo_streaming_aligned_low(
    benchmark: Any, aligned_low_pairs_2048: list[tuple[int, int]]
) -> None:
    cache = MemoCache(cutoff_bits=16)

    def run_streaming() -> None:
        cache.reset_all()
        for a, b in aligned_low_pairs_2048:
            memo_karatsuba_multiply_iterative(a, b, cache)

    benchmark.pedantic(run_streaming, rounds=5, iterations=1)


def test_memo_workload_suite_metrics() -> None:
    # Evaluates metrics across workloads A, B, D, G, H
    cutoff = 16
    workload_a = workload_generators.generate_workload_a_independent_random(
        10, 2048, 42
    )
    workload_b = workload_generators.generate_workload_b_exact_repeated_pair(
        10, 2048, 42
    )
    workload_d = workload_generators.generate_workload_d_aligned_low_subtree(
        10, 2048, 512, 42
    )

    # 1. Workload B (Exact repeated pair)
    cache_b = MemoCache(cutoff_bits=cutoff)
    st_b1 = karatsuba.KaratsubaStats()
    memo_karatsuba_multiply_iterative(
        workload_b[0][0], workload_b[0][1], cache_b, st_b1
    )
    cold_work = st_b1.base_limb_products

    st_b2 = karatsuba.KaratsubaStats()
    memo_karatsuba_multiply_iterative(
        workload_b[1][0], workload_b[1][1], cache_b, st_b2
    )
    assert st_b2.base_limb_products == 0
    assert cache_b.weighted_work_avoided == cold_work
    assert st_b2.pruned_work_fraction(cold_work) == 1.0

    # 2. Workload D (Aligned low subtree)
    cache_d = MemoCache(cutoff_bits=cutoff)
    st_d1 = karatsuba.KaratsubaStats()
    for a, b in workload_d:
        memo_karatsuba_multiply_iterative(a, b, cache_d, st_d1)
    assert cache_d.exec_hits > 0
    assert cache_d.weighted_work_avoided > 0

    # 3. Workload A (Independent random in cold mode)
    cache_a = MemoCache(cutoff_bits=cutoff)
    st_a = karatsuba.KaratsubaStats()
    for a, b in workload_a:
        memo_karatsuba_multiply_iterative(a, b, cache_a, st_a)
    assert st_a.base_limb_products > 0
