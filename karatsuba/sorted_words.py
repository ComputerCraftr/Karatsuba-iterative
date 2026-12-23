# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Sparse products of nondecreasing most-significant-first digit words."""

from collections import Counter
from dataclasses import dataclass
from operator import index
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

_MIN_BASE = 2


def _base(radix: int) -> int:
    if index(radix) < _MIN_BASE:
        msg = "radix must be at least two"
        raise ValueError(msg)
    return index(radix)


@dataclass(frozen=True, slots=True)
class SparseProduct:
    """An exact quotient of a sparse polynomial in radix by a positive divisor."""

    radix: int
    terms: tuple[tuple[int, int], ...]
    divisor: int

    def __int__(self) -> int:
        """Materialize only on request, checking the repunit division."""
        numerator = sum(c * pow(self.radix, e) for e, c in self.terms)
        result, remainder = divmod(numerator, self.divisor)
        if remainder:
            msg = "inexact sorted-word division"
            raise ArithmeticError(msg)
        return result

    def modulo(self, modulus: int) -> int:
        """Reduce without expansion, including when the divisor has no inverse."""
        q = index(modulus)
        if q <= 0:
            msg = "positive modulus required"
            raise ValueError(msg)
        period = q * self.divisor
        residue = sum(c * pow(self.radix, e, period) for e, c in self.terms) % period
        return residue // self.divisor


@dataclass(frozen=True, slots=True)
class SortedWord:
    """Store only present digits and their multiplicities, including leading zeros."""

    radix: int
    runs: tuple[tuple[int, int], ...]

    def __post_init__(self) -> None:
        """Validate canonical ascending runs, even for a direct constructor call."""
        base = _base(self.radix)
        previous = -1
        for digit, count in self.runs:
            if not previous < index(digit) < base or index(count) <= 0:
                msg = "expected increasing in-range digits with positive counts"
                raise ValueError(msg)
            previous = digit

    @classmethod
    def from_counts(cls, radix: int, counts: Mapping[int, int]) -> Self:
        """Construct a sorted word from a sparse histogram."""
        return cls(radix, tuple(sorted(counts.items())))

    @classmethod
    def from_digits(cls, radix: int, digits: Iterable[int]) -> Self:
        """Validate nondecreasing input in one pass, without sorting it."""
        counts: Counter[int] = Counter()
        previous = -1
        for digit in digits:
            if index(digit) < previous:
                msg = "unsorted digits"
                raise ValueError(msg)
            counts[digit] += 1
            previous = digit
        return cls(radix, tuple(counts.items()))

    def numerator(self) -> tuple[tuple[int, int], ...]:
        """Group thresholds with equal suffix lengths in (radix - 1) times the word."""
        length = sum(n for d, n in self.runs if d)
        previous = 0
        terms = []
        for digit, count in self.runs:
            if digit:
                terms.append((length, digit - previous))
                previous = digit
                length -= count
        if previous:
            terms.append((0, -previous))
        return tuple(terms)

    def __int__(self) -> int:
        """Materialize this word as an integer."""
        return int(SparseProduct(self.radix, self.numerator(), self.radix - 1))

    def scale(self, scalar: int) -> SparseProduct:
        """Keep the signed scalar product sparse until materialization."""
        factor = index(scalar)
        terms = tuple((e, factor * c) for e, c in self.numerator()) if factor else ()
        return SparseProduct(self.radix, terms, self.radix - 1)

    def product(self, other: Self) -> SparseProduct:
        """Convolve numerator terms, combining equal powers before any expansion."""
        if self.radix != other.radix:
            msg = "both words must have the same radix"
            raise ValueError(msg)
        powers: Counter[int] = Counter()
        right = other.numerator()
        for i, x in self.numerator():
            for j, y in right:
                powers[i + j] += x * y
        terms = tuple((e, c) for e, c in sorted(powers.items()) if c)
        return SparseProduct(self.radix, terms, (self.radix - 1) ** 2)
