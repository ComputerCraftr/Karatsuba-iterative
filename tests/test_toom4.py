"""Check experimental Toom-4 arithmetic."""

import random

import pytest

from benchmarks.toom4 import interpolate, toom4


@pytest.mark.parametrize(
    ("x", "y"), [(0, 2), (1, -3), (-13245, 23455), (-12345, -34567), (2**103 + 1, 2**69 - 1)]
)
def test_signs_and_uneven(x: int, y: int) -> None:
    assert toom4(x, y, 8, {}) == x * y


def test_random_correctness() -> None:
    rng = random.Random(91)
    for _ in range(50):
        x = rng.getrandbits(rng.randrange(9, 200))
        y = rng.getrandbits(rng.randrange(9, 200))
        assert toom4(x, y, 16, {}) == x * y


def test_interpolation_exact() -> None:
    coefficients = (9, -12, 33, -4, 5, -7, 18)
    values = (
        *(sum(c * p**i for i, c in enumerate(coefficients)) for p in (0, 1, -1, 2, -2, 3)),
        coefficients[-1],
    )
    assert interpolate(values) == coefficients
    with pytest.raises(ValueError, match="not integral"):
        interpolate((0, 1, 0, 0, 0, 0, 0))


def test_tiny_cutoff_terminates() -> None:
    assert toom4(2**40 - 1, 2**39 - 1, 0) == (2**40 - 1) * (2**39 - 1)
