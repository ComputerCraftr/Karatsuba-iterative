from typing import Any

import pytest

from benchmarks import workload_generators
from karatsuba import (
    MemoCache,
    karatsuba_cold_work,
    memo_karatsuba_multiply_iterative,
    memo_karatsuba_multiply_recursive,
)


@pytest.fixture(scope="module")
def repeat_calls_dataset() -> list[tuple[int, int]]:
    return workload_generators.generate_workload_b_exact_repeated_pair(
        count=5, bit_len=1024, seed=42
    )


@pytest.fixture(scope="module")
def shared_subproblem_dataset() -> list[tuple[int, int]]:
    return workload_generators.generate_workload_d_aligned_low_subtree(
        count=5, total_bits=2048, fixed_bits=512, seed=42
    )


def test_benchmark_memo_iterative_cold(
    benchmark: Any, repeat_calls_dataset: list[tuple[int, int]]
) -> None:
    cache = MemoCache(cutoff_bits=16)

    def run_cold() -> None:
        cache.clear_entries()
        for a, b in repeat_calls_dataset:
            memo_karatsuba_multiply_iterative(a, b, cache)

    benchmark.pedantic(run_cold, rounds=5, iterations=1)


def test_benchmark_memo_iterative_warm(
    benchmark: Any, repeat_calls_dataset: list[tuple[int, int]]
) -> None:
    cache = MemoCache(cutoff_bits=16)
    for a, b in repeat_calls_dataset:
        memo_karatsuba_multiply_iterative(a, b, cache)

    def run_warm() -> None:
        for a, b in repeat_calls_dataset:
            memo_karatsuba_multiply_iterative(a, b, cache)

    benchmark.pedantic(run_warm, rounds=5, iterations=1)


def test_benchmark_memo_shared_subproblems(
    benchmark: Any, shared_subproblem_dataset: list[tuple[int, int]]
) -> None:
    pairs = shared_subproblem_dataset
    low_a = pairs[0][0] & ((1 << 512) - 1)
    low_b = pairs[0][1] & ((1 << 512) - 1)
    cw_block = karatsuba_cold_work(low_a, low_b, cutoff_bits=16)
    cache = MemoCache(cutoff_bits=16)

    def setup_bench() -> tuple[tuple[()], dict[str, Any]]:
        cache.reset_all()
        cache.insert(low_a, low_b, low_a * low_b, cw_block)
        return (), {}

    def run_shared() -> None:
        for a, b in pairs:
            memo_karatsuba_multiply_iterative(a, b, cache)

    benchmark.pedantic(run_shared, setup=setup_bench, rounds=5, iterations=1)


def test_benchmark_memo_iterative_vs_recursive_fast(
    benchmark: Any, repeat_calls_dataset: list[tuple[int, int]]
) -> None:
    cache_it = MemoCache(cutoff_bits=16)
    cache_rec = MemoCache(cutoff_bits=16)

    def run_it() -> None:
        cache_it.reset_metrics()
        for a, b in repeat_calls_dataset:
            memo_karatsuba_multiply_iterative(a, b, cache_it)

    def run_rec() -> None:
        cache_rec.reset_metrics()
        for a, b in repeat_calls_dataset:
            memo_karatsuba_multiply_recursive(a, b, cache_rec)

    benchmark.pedantic(run_it, rounds=5, iterations=1)
