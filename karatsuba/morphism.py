# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Evaluate finite symbol substitutions with shared recursive summaries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, SupportsInt

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence


class PackedProduct(Protocol):
    """Provide the session operations used for repeated packed multiplication."""

    def pack(self, value: int) -> object:
        """Prepare an integer for repeated use."""
        ...

    def product(self, x: object, y: object) -> object:
        """Multiply two prepared integers."""
        ...


@dataclass(frozen=True, slots=True)
class Summary:
    """Store a base-b digit sequence as an integer and its exact length."""

    value: int
    length: int


type SummaryVisit = Callable[[int, int, SummaryVisit], Summary]
type ProductVisit = Callable[[int, int, ProductVisit], tuple[int, int, int]]


class Morphism:
    """Map base-b digits to finite replacement words and evaluate their iterates."""

    def __init__(
        self,
        base: int,
        rules: Mapping[int, Sequence[int]],
        *,
        coding: Mapping[int, int] | None = None,
    ) -> None:
        """Copy and validate replacement rules, preserving empty replacements."""
        if base < 2:  # noqa: PLR2004
            raise ValueError(base)
        self.base = base
        self.coding = dict(coding) if coding is not None else None
        if self.coding is not None:
            for encoded in self.coding.values():
                if not 0 <= encoded < base:
                    raise ValueError(encoded)
        self.rules = {key: tuple(word) for key, word in rules.items()}
        for key, word in self.rules.items():
            self._check_digit(key)
            for digit in word:
                self._check_digit(digit)

    def _check_digit(self, digit: int) -> None:
        if self.coding is None:
            if not 0 <= digit < self.base:
                raise ValueError(digit)
        elif digit not in self.coding:
            raise ValueError(digit)

    def evaluate(self, word: Sequence[int], depth: int, *, modulus: int | None = None) -> Summary:  # noqa: C901
        """Evaluate the expanded digits exactly or modulo a positive modulus."""
        if depth < 0:
            raise ValueError(depth)
        if modulus is not None and modulus <= 0:
            raise ValueError(modulus)
        cache: dict[tuple[int, int], Summary] = {}
        powers: dict[int, int] = {}

        def shift(length: int) -> int:
            if length not in powers:
                powers[length] = pow(self.base, length, modulus) if modulus else self.base**length
            return powers[length]

        def join(parts: Sequence[Summary]) -> Summary:
            value, length = 0, 0
            for part in parts:
                value = value * shift(part.length) + part.value
                if modulus is not None:
                    value %= modulus
                length += part.length
            return Summary(value, length)

        def symbol(digit: int, level: int, visit: SummaryVisit) -> Summary:
            key = digit, level
            if key not in cache:
                if level == 0:
                    encoded = digit if self.coding is None else self.coding[digit]
                    cache[key] = Summary(encoded if modulus is None else encoded % modulus, 1)
                else:
                    cache[key] = join(
                        [
                            visit(child, level - 1, visit)
                            for child in self.rules.get(digit, (digit,))
                        ]
                    )
            return cache[key]

        for digit in word:
            self._check_digit(digit)
        return join([symbol(digit, depth, symbol) for digit in word])

    def multiply(
        self, left: Sequence[int], right: Sequence[int], depth: int, *, modulus: int | None = None
    ) -> int:
        """Multiply two evaluated words, optionally reducing modulo a modulus."""
        a = self.evaluate(left, depth, modulus=modulus).value
        b = self.evaluate(right, depth, modulus=modulus).value
        result = a * b
        return result if modulus is None else result % modulus

    def multiply_scalar(  # noqa: C901
        self,
        word: Sequence[int],
        depth: int,
        scalar: int,
        *,
        modulus: int | None = None,
        limb_digits: int = 1,
    ) -> Summary:
        """Multiply an expanded word using symbol products and base-b^m limb shifts."""
        if depth < 0:
            raise ValueError(depth)
        if modulus is not None and modulus <= 0:
            raise ValueError(modulus)
        if limb_digits < 1:
            raise ValueError(limb_digits)
        cache: dict[tuple[int, int], tuple[int, int, int]] = {}
        radix = self.base**limb_digits

        def shift_limbs(value: int, length: int) -> int:
            limb_offset, digit_offset = divmod(length, limb_digits)
            sign = -1 if value < 0 else 1
            remaining = abs(value)
            carry = 0
            limbs = [0] * limb_offset
            scale = self.base**digit_offset
            while remaining or carry:
                remaining, limb = divmod(remaining, radix)
                carry, digit = divmod(limb * scale + carry, radix)
                limbs.append(digit)
            result = 0
            for limb in reversed(limbs):
                result = result * radix + limb
            return sign * result

        def join(parts: Sequence[tuple[int, int, int]]) -> tuple[int, int, int]:
            value, length, factor = 0, 0, 1
            for child_value, child_length, child_factor in parts:
                if modulus is None:
                    value = shift_limbs(value, child_length) + child_value
                    factor = 0
                else:
                    value = (value * child_factor + child_value) % modulus
                    factor = factor * child_factor % modulus
                length += child_length
            return value, length, factor

        def symbol(digit: int, level: int, visit: ProductVisit) -> tuple[int, int, int]:
            key = digit, level
            if key not in cache:
                if level == 0:
                    encoded = digit if self.coding is None else self.coding[digit]
                    value = scalar * encoded
                    cache[key] = (
                        value if modulus is None else value % modulus,
                        1,
                        self.base if modulus is None else self.base % modulus,
                    )
                else:
                    cache[key] = join(
                        [
                            visit(child, level - 1, visit)
                            for child in self.rules.get(digit, (digit,))
                        ]
                    )
            return cache[key]

        for digit in word:
            self._check_digit(digit)
        value, length, _ = join([symbol(digit, depth, symbol) for digit in word])
        return Summary(value, length)

    def packed_multiply(
        self,
        left: Sequence[int],
        right: Sequence[int],
        depth: int,
        session: PackedProduct,
        *,
        repeats: int = 1,
    ) -> list[int]:
        """Pack exact expanded operands once and return repeated session products."""
        if repeats < 0:
            raise ValueError(repeats)
        a = session.pack(self.evaluate(left, depth).value)
        b = session.pack(self.evaluate(right, depth).value)
        return [int(session.product(a, b)) for _ in range(repeats)]  # type: ignore[call-overload]


class BlockMultiplier:
    """Reuse packed block products within one fixed scalar and radix context."""

    def __init__(self, scalar: int, base: int, limb_digits: int, session: PackedProduct) -> None:
        """Bind the scalar, radix and owning session for the cache lifetime."""
        if base < 2 or limb_digits < 1:  # noqa: PLR2004
            raise ValueError((base, limb_digits))
        self._radix: int = base**limb_digits
        self._session = session
        self._scalar_sign = -1 if scalar < 0 else 1
        self._scalar = session.pack(abs(scalar))
        self._products: dict[int, int] = {}

    @property
    def radix(self) -> int:
        """Return the fixed base-b^m radix of this context."""
        return self._radix

    def multiply_limbs(self, value: SupportsInt) -> tuple[int, tuple[int, ...]]:
        """Return sign and little-endian radix limbs without output conversion."""
        value = int(value)
        sign = (-1 if value < 0 else 1) * self._scalar_sign
        remaining = abs(value)
        carry = 0
        output: list[int] = []
        while remaining or carry:
            remaining, block = divmod(remaining, self._radix)
            if block not in self._products and block != 0:
                self._products[block] = int(
                    self._session.product(self._scalar, self._session.pack(block))
                )  # type: ignore[call-overload]
            carry, digit = divmod(self._products.get(block, 0) + carry, self._radix)
            output.append(digit)
        return sign, tuple(output)

    def multiply(self, value: SupportsInt) -> int:
        """Multiply an opaque integer and convert its radix limbs to an integer."""
        sign, limbs = self.multiply_limbs(value)
        result = 0
        for limb in reversed(limbs):
            result = result * self._radix + limb
        return sign * result
