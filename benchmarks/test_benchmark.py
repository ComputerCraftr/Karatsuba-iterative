import random
from typing import TYPE_CHECKING

import pytest

import karatsuba

if TYPE_CHECKING:
    from benchmarks import Benchmark

BIT_SIZES = [128, 256, 512, 1023, 1024, 1025, 2048, 4096, 8192, 16384]
CUTOFF_SWEEP = [256, 512, 768, 1024, 1536, 2048, 3072]


@pytest.fixture(scope="module")
def pregenerated_operands() -> dict[int, list[tuple[int, int]]]:
    random.seed(42)
    dataset: dict[int, list[tuple[int, int]]] = {}
    for nbits in BIT_SIZES:
        pairs = [(random.getrandbits(nbits), random.getrandbits(nbits)) for _ in range(20)]
        dataset[nbits] = pairs
    return dataset


@pytest.mark.parametrize("nbits", BIT_SIZES)
def test_benchmark_python_native_by_bits(
    benchmark: Benchmark,
    pregenerated_operands: dict[int, list[tuple[int, int]]],
    nbits: int,
) -> None:
    pairs = pregenerated_operands[nbits]

    def run_native() -> None:
        for a, b in pairs:
            _ = a * b

    benchmark(run_native)


@pytest.mark.parametrize("nbits", BIT_SIZES)
def test_benchmark_iterative_by_bits(
    benchmark: Benchmark,
    pregenerated_operands: dict[int, list[tuple[int, int]]],
    nbits: int,
) -> None:
    pairs = pregenerated_operands[nbits]

    def run_iterative() -> None:
        for a, b in pairs:
            karatsuba.karatsuba_multiply_iterative(a, b, cutoff_bits=1024)

    benchmark(run_iterative)


@pytest.mark.parametrize("nbits", BIT_SIZES)
def test_benchmark_recursive_by_bits(
    benchmark: Benchmark,
    pregenerated_operands: dict[int, list[tuple[int, int]]],
    nbits: int,
) -> None:
    pairs = pregenerated_operands[nbits]

    def run_recursive() -> None:
        for a, b in pairs:
            karatsuba.karatsuba_multiply_recursive(a, b, cutoff_bits=1024)

    benchmark(run_recursive)


@pytest.mark.parametrize("cutoff", CUTOFF_SWEEP)
def test_benchmark_cutoff_sweep(
    benchmark: Benchmark,
    pregenerated_operands: dict[int, list[tuple[int, int]]],
    cutoff: int,
) -> None:
    pairs = pregenerated_operands[4096]

    def run_iterative_cutoff() -> None:
        for a, b in pairs:
            karatsuba.karatsuba_multiply_iterative(a, b, cutoff_bits=cutoff)

    benchmark(run_iterative_cutoff)


def test_stats_reporting_suite(
    pregenerated_operands: dict[int, list[tuple[int, int]]],
) -> None:
    # Untimed stats collection for reporting metrics across bit sizes
    results: dict[int, karatsuba.KaratsubaStats] = {}
    for nbits in [512, 1024, 2048, 4096, 8192]:
        pairs = pregenerated_operands[nbits]
        st = karatsuba.KaratsubaStats()
        for a, b in pairs:
            karatsuba.karatsuba_multiply_iterative(a, b, cutoff_bits=1024, stats=st)
        results[nbits] = st
        assert st.eval_nodes > 0
        assert st.base_limb_products > 0
