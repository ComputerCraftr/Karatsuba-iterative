# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Evaluate finite symbol substitutions with shared recursive summaries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, SupportsInt

from karatsuba.packed_dag import prepare

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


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

    def evaluate(self, word: Sequence[int], depth: int, *, modulus: int | None = None) -> Summary:
        """Evaluate the expanded digits exactly or modulo a positive modulus."""
        return self.multiply_scalar(word, depth, 1, modulus=modulus)

    def multiply(
        self, left: Sequence[int], right: Sequence[int], depth: int, *, modulus: int | None = None
    ) -> int:
        """Multiply two evaluated words, optionally reducing modulo a modulus."""
        a = self.evaluate(left, depth, modulus=modulus).value
        b = self.evaluate(right, depth, modulus=modulus).value
        result = a * b
        return result if modulus is None else result % modulus

    def multiply_scalar(
        self,
        word: Sequence[int],
        depth: int,
        scalar: int,
        *,
        modulus: int | None = None,
        limb_digits: int | None = None,
    ) -> Summary:
        """Multiply an expanded word using symbol products and base-b^m limb shifts."""
        if depth < 0:
            raise ValueError(depth)
        if modulus is not None and modulus <= 0:
            raise ValueError(modulus)
        plan = prepare(
            self, word, scalar if modulus is None else scalar % modulus, limb_digits=limb_digits
        )
        if modulus is None:
            packed = plan.run(depth)
            return Summary(int(packed), packed.length)
        q = modulus
        layer = [(scalar % q * d % q, 1, self.base % q) for d in plan.coding]

        def join(children: Sequence[int]) -> tuple[int, int, int]:
            value, length, power = 0, 0, 1 % q
            for child in children:
                v, n, p = layer[child]
                value = (value * p + v) % q
                power = power * p % q
                length += n
            return value, length, power

        for _ in range(depth):
            layer = [join(rule) for rule in plan.rules]
        value, length, _ = join(plan.seed)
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
