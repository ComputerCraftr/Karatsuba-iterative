# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Multiply a collection of integers with a balanced product tree."""

from __future__ import annotations

import heapq
from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable

try:
    _native: Any = import_module("karatsuba._factors")
except ImportError:
    _native = None


def product(  # noqa: C901
    factors: Iterable[int], *, strategy: str = "balanced", pack_bits: int = 64
) -> int:
    """Return the exact product, using a balanced tree by default."""
    if strategy not in {"weighted", "balanced", "packed"}:
        msg = "strategy must be weighted, balanced or packed"
        raise ValueError(msg)
    if strategy == "packed":
        if pack_bits not in (32, 64):
            msg = "pack_bits must be 32 or 64"
            raise ValueError(msg)
        if _native is not None:
            return int(_native.product(factors, f"packed{pack_bits}"))
        packed: list[int] = []
        accumulator = 1
        for value in factors:
            if not isinstance(value, int):
                msg = "factors must be integers"
                raise TypeError(msg)
            if abs(accumulator * value) >= 1 << pack_bits:
                packed.append(accumulator)
                accumulator = value
            else:
                accumulator *= value
        packed.append(accumulator)
        return product(packed)
    if _native is not None:
        return int(_native.product(factors, strategy))
    heap: list[tuple[int, int, int]] = []
    for order, value in enumerate(factors):
        if not isinstance(value, int):
            msg = "factors must be integers"
            raise TypeError(msg)
        heap.append((value.bit_length() if strategy == "weighted" else 0, order, value))
    heapq.heapify(heap)
    order = len(heap)
    while len(heap) > 1:
        left_width, _, left = heapq.heappop(heap)
        right_width, _, right = heapq.heappop(heap)
        value = left * right
        width = value.bit_length() if strategy == "weighted" else max(left_width, right_width) + 1
        heapq.heappush(heap, (width, order, value))
        order += 1
    return heap[0][2] if heap else 1


def verify_factorization(  # noqa: C901, PLR0911, PLR0912
    n: int, factors: Iterable[Iterable[int]]
) -> bool:
    """Check exact equality with a product of nonnegative integer powers."""
    if not isinstance(n, int):
        msg = "n must be an integer"
        raise TypeError(msg)
    if _native is not None:
        return bool(_native.verify_factorization(n, factors))
    terms = [tuple(term) for term in factors]
    for base, exponent in terms:
        if not isinstance(base, int) or not isinstance(exponent, int):
            msg = "bases and exponents must be integers"
            raise TypeError(msg)
        if exponent < 0:
            msg = "exponents must be nonnegative"
            raise ValueError(msg)
    if any(base == 0 and exponent for base, exponent in terms):
        return n == 0
    if n == 0:
        return False
    odd: list[tuple[int, int]] = []
    twos = 0
    sign = 1
    for base, exponent in terms:
        if exponent == 0:
            continue
        if base < 0 and exponent & 1:
            sign = -sign
        magnitude = abs(base)
        shift = (magnitude & -magnitude).bit_length() - 1
        twos += shift * exponent
        magnitude >>= shift
        if magnitude > 1:
            odd.append((magnitude, exponent))
    if (n < 0) != (sign < 0):
        return False
    target = abs(n)
    if (target & -target).bit_length() - 1 != twos:
        return False
    if not odd:
        return target == 1 << twos
    bit_count = target.bit_length()
    lower = 1 + twos + sum((base.bit_length() - 1) * exponent for base, exponent in odd)
    upper = twos + sum(base.bit_length() * exponent for base, exponent in odd)
    if not lower <= bit_count <= upper:
        return False
    residue = 1
    for base, exponent in terms:
        residue = (residue * pow(base, exponent, 1 << 64)) & ((1 << 64) - 1)
    if residue != n % (1 << 64):
        return False
    return product(pow(base, exponent) for base, exponent in odd) == target >> twos
