import random
from typing import Any

import pytest

import karatsuba


@pytest.fixture(scope="module")
def split_data() -> list[tuple[int, int, int]]:
    random.seed(42)
    items = []
    for bit_len in [128, 512, 2048, 8192]:
        shift = (bit_len // 2 // 16) * 16
        for _ in range(50):
            items.append(
                (random.getrandbits(bit_len), random.getrandbits(bit_len), shift)
            )
    return items


def test_benchmark_split_masking(
    benchmark: Any, split_data: list[tuple[int, int, int]]
) -> None:
    def run_masking() -> None:
        for a, b, shift in split_data:
            karatsuba.karatsuba_split_inputs(a, b, shift)

    benchmark(run_masking)


def test_benchmark_split_shift_subtract(
    benchmark: Any, split_data: list[tuple[int, int, int]]
) -> None:
    def run_shift_subtract() -> None:
        for a, b, shift in split_data:
            karatsuba.karatsuba_split_inputs_shift_subtract(a, b, shift)

    benchmark(run_shift_subtract)
