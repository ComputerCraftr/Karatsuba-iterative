import math
import random

import pytest

from karatsuba.factors import product, verify_factorization


@pytest.mark.parametrize("strategy", ["weighted", "balanced", "packed"])
def test_products(strategy: str) -> None:
    rng = random.Random(199)
    cases = [[], [0], [-1], [2, -3, 0, 5], [7] * 17]
    cases.extend(
        [
            [rng.getrandbits(bits) * (-1 if i % 2 else 1) for i in range(19)]
            for bits in (1, 31, 127, 513)
        ]
    )
    for factors in cases:
        assert product(iter(factors), strategy=strategy) == math.prod(factors)


def test_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="strategy"):
        product([1], strategy="bad")
    with pytest.raises(TypeError):
        product([1, "2"])  # type: ignore[list-item]


def test_verify_exact_and_rejections() -> None:
    assert verify_factorization(-108, [(2, 2), (-3, 3)])
    assert verify_factorization(1, [])
    assert verify_factorization(0, [(0, 1)])
    assert verify_factorization(1, [(0, 0)])
    assert not verify_factorization(9, [(3, 3)])
    assert not verify_factorization(0, [])
    assert not verify_factorization(1, [(2, 100000000)])
    with pytest.raises(ValueError, match="nonnegative"):
        verify_factorization(2, [(2, -1)])


def test_verify_even_composites_and_extreme_exponents() -> None:
    assert verify_factorization(-(2**12) * (3**4) * 5, [(-12, 4), (-2, 4), (-5, 1)])
    assert not verify_factorization((2**12) * (3**4) * 5, [(-12, 4), (-2, 4), (-5, 1)])
    assert verify_factorization(1, [(0, 0), (-1, 10**30)])
    assert verify_factorization(0, [(2, 10**30), (0, 1)])
    assert not verify_factorization(3, [(6, 10**30)])
    assert verify_factorization(2**1000, [(2, 400), (4, 300)])


def test_packing_boundaries() -> None:
    values = [(1 << 32) - 1, 2, -1, (1 << 64) - 1, 3]
    assert product(values, strategy="packed", pack_bits=32) == math.prod(values)
    assert product(values, strategy="packed", pack_bits=64) == math.prod(values)
    with pytest.raises(ValueError, match="pack_bits"):
        product(values, strategy="packed", pack_bits=16)


def test_native_verification_if_available() -> None:
    native = pytest.importorskip("karatsuba._factors")
    examples = [
        (1, []),
        (0, [(0, 1), (7, 10**30)]),
        (1, [(0, 0), (-1, 10**30)]),
        (-108, [(2, 2), (-3, 3)]),
        (2**1000, [(4, 300), (2, 400)]),
    ]
    for value, factors in examples:
        assert native.verify_factorization(value, factors)
        assert not native.verify_factorization(value + 1, factors)
    assert not native.verify_factorization(1, [(6, 10**30)])


def test_generator_pairs_and_validation_before_zero() -> None:
    assert verify_factorization(-108, (iter(pair) for pair in [(2, 2), (-3, 3)]))
    with pytest.raises(ValueError, match="nonnegative"):
        verify_factorization(0, [(0, 1), (2, -1)])


def test_residue_collision_requires_exact_equality() -> None:
    terms = [(15, 20), (15, 10), (21, 13), (8, 25)]
    target = 15**30 * 21**13 * 8**25
    wrong = target ^ (1 << 80)
    assert wrong.bit_length() == target.bit_length()
    assert wrong % (1 << 64) == target % (1 << 64)
    assert verify_factorization(target, terms)
    assert not verify_factorization(wrong, terms)
    assert not verify_factorization(-target, terms)
