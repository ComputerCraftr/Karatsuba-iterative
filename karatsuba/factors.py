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


def product(factors: Iterable[int], *, strategy: str = "weighted") -> int:
    """Return the exact product, multiplying smaller values first by default."""
    if strategy not in {"weighted", "balanced", "packed"}:
        msg = "strategy must be weighted, balanced or packed"
        raise ValueError(msg)
    if strategy == "packed":
        packed: list[int] = []
        accumulator = 1
        for value in factors:
            if not isinstance(value, int):
                msg = "factors must be integers"
                raise TypeError(msg)
            if abs(accumulator * value) >= 1 << 63:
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


def verify_factorization(n: int, factors: Iterable[tuple[int, int]]) -> bool:
    """Check exact equality with a product of nonnegative integer powers."""
    if not isinstance(n, int):
        msg = "n must be an integer"
        raise TypeError(msg)
    terms = list(factors)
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
    lower = sum((abs(base).bit_length() - 1) * exponent for base, exponent in terms if base)
    if lower >= abs(n).bit_length():
        return False
    residue = 1
    for base, exponent in terms:
        residue = (residue * pow(base, exponent, 1 << 64)) & ((1 << 64) - 1)
    if residue != n % (1 << 64):
        return False
    return product(pow(base, exponent) for base, exponent in terms) == n
