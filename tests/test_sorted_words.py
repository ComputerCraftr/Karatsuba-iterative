import itertools
from functools import reduce

import pytest

from karatsuba.sorted_words import SortedWord, SparseProduct


@pytest.mark.parametrize("base", [2, 3, 7, 10, 12])
def test_literal_products(base: int) -> None:
    for digits in itertools.combinations_with_replacement(range(base), 4):
        left = SortedWord.from_digits(base, digits)
        right = SortedWord.from_digits(base, [0, *digits[1:], base - 1])
        a = reduce(lambda x, d: x * base + d, digits, 0)
        b = reduce(lambda x, d: x * base + d, [*digits[1:], base - 1], 0)
        assert int(left) == a
        product = left.product(right)
        assert int(product) == a * b
        for q in (1, 2, 9, 81, 101):
            assert product.modulo(q) == a * b % q


def test_sparse_huge_base_and_length() -> None:
    b, n = 10**100 + 1, 10**50
    word = SortedWord.from_counts(b, {0: n, b - 1: n})
    square = word.product(word)
    assert len(square.terms) == 3
    assert square.modulo(1000) == (pow(b, n, 1000) - 1) ** 2 % 1000
    assert int(SortedWord.from_digits(10, [])) == int(SortedWord.from_counts(10, {0: n})) == 0


def test_validation() -> None:
    for base, digits in ((10, [2, 1]), (2, [2]), (2, [-1]), (1, [])):
        with pytest.raises(ValueError, match=r"unsorted|in-range|radix"):
            SortedWord.from_digits(base, digits)
    with pytest.raises(ValueError, match="positive counts"):
        SortedWord.from_counts(10, {1: -1})
    with pytest.raises(ValueError, match="same radix"):
        SortedWord.from_counts(2, {}).product(SortedWord.from_counts(3, {}))
    with pytest.raises(ValueError, match="positive modulus"):
        SortedWord.from_counts(2, {}).product(SortedWord.from_counts(2, {})).modulo(0)
    with pytest.raises(ArithmeticError):
        int(SparseProduct(2, ((0, 1),), 2))


@pytest.mark.parametrize(("base", "digit"), [(2, 0), (2, 1), (10, 9), (12, 7)])
def test_scale(base: int, digit: int) -> None:
    word = SortedWord.from_digits(base, [digit])
    scalar = -(1 << 203) + 47
    assert int(word.scale(scalar)) == scalar * digit
    assert word.scale(scalar).modulo(9) == scalar * digit % 9
    assert int(word.scale(0)) == 0
