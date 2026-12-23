# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Multiplication at runtime radix-aligned split positions."""

from __future__ import annotations

from collections import OrderedDict
from importlib import import_module
from itertools import islice
from operator import index
from typing import Any

try:
    _native: Any = import_module("karatsuba._radix")
except ImportError:
    _native = None

_MIN_RADIX = 2


def pack_parameters(radix: int, bits: int = 32) -> tuple[int, int]:
    """Return the largest power of radix fitting in an unsigned limb."""
    radix = index(radix)
    if radix < _MIN_RADIX or bits not in (32, 64):
        msg = "radix must be at least 2 and bits must be 32 or 64"
        raise ValueError(msg)
    limit = (1 << bits) - 1
    power, exponent = 1, 0
    while power <= limit // radix:
        power *= radix
        exponent += 1
    return power, exponent


def pack(value: int, radix: int, bits: int = 32) -> tuple[int, ...]:
    """Convert a nonnegative integer into little-endian packed radix limbs."""
    if value < 0:
        msg = "packed magnitude must be nonnegative"
        raise ValueError(msg)
    base, exponent = pack_parameters(radix, bits)
    if not exponent:
        msg = "radix does not fit in the selected native limb"
        raise ValueError(msg)
    result: list[int] = []
    while value:
        value, remainder = divmod(value, base)
        result.append(remainder)
    return tuple(result)


def unpack(limbs: tuple[int, ...], radix: int, bits: int = 32) -> int:
    """Convert little-endian packed radix limbs into an integer."""
    base, exponent = pack_parameters(radix, bits)
    if not exponent or any(value < 0 or value >= base for value in limbs):
        msg = "invalid packed radix limb"
        raise ValueError(msg)
    result = 0
    for value in reversed(limbs):
        result = result * base + value
    return result


class RadixSession:
    """Reuse exact products within one radix and cutoff configuration."""

    def __init__(self, radix: int, *, capacity: int = 256, cutoff: int = 32) -> None:
        """Configure the radix, cache capacity and cutoff in radix digits."""
        if radix < _MIN_RADIX or capacity < 0 or cutoff < 1:
            msg = "radix must be at least 2, capacity nonnegative, and cutoff positive"
            raise ValueError(msg)
        self._radix = index(radix)
        self.capacity = capacity
        self.cutoff = cutoff
        self._cache: OrderedDict[tuple[int, int], int] = OrderedDict()
        self._hints: tuple[int, ...] = ()
        self.hits = self.shifts = self.toom_nodes = 0

    @property
    def radix(self) -> int:
        """Bind the entire exact key space to a single immutable radix."""
        return self._radix

    def clear(self) -> None:
        """Discard cached products."""
        self._cache.clear()
        self.hits = self.shifts = self.toom_nodes = 0

    def _digits(self, value: int) -> int:
        # Binary search uses exact comparisons including powers of the radix.
        lo, hi = 0, value.bit_length() // (self.radix.bit_length() - 1) + 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.radix**mid <= value:
                lo = mid
            else:
                hi = mid
        return hi

    def _choose(self, x: int, y: int, small: int, large: int) -> tuple[int, int]:
        third = (large + 2) // 3
        default = (3, third) if 2 * third < small else (2, small // 2)
        if not self._hints:
            return default
        candidates = dict.fromkeys([default, (2, small // 2)])
        for hint in self._hints:
            for width in (hint, large - hint):
                if small // 3 <= width <= small - small // 3:
                    candidates[2, width] = None
            for width in (hint, (large - hint) // 2):
                if 2 * width < small and 3 * width >= large:
                    candidates[3, width] = None

        def cost(plan: tuple[int, int]) -> int:
            arity, width = plan
            high = (arity - 1) * width
            base = self.radix**width
            top = self.radix**high
            low_pair = x % base, y % base
            high_pair = x // top, y // top
            low_hit = (min(low_pair), max(low_pair)) in self._cache
            high_hit = (min(high_pair), max(high_pair)) in self._cache
            middle = max(width, large - high)
            return (
                (0 if low_hit else width**2)
                + (0 if high_hit else (large - high) * (small - high))
                + (2 * arity - 3) * middle**2
            )

        chosen = min(candidates, key=cost)
        self.shifts += int(chosen != default)
        return chosen

    def multiply(self, x: int, y: int, *, algorithm: str = "adaptive") -> int:
        """Multiply signed integers using radix-aligned Karatsuba splits."""
        if algorithm not in {"adaptive", "karatsuba", "toom3", "schoolbook"}:
            msg = "unsupported radix algorithm"
            raise ValueError(msg)
        x, y = index(x), index(y)
        self._hints = (
            tuple(dict.fromkeys(self._digits(b) for _, b in islice(reversed(self._cache), 16)))
            if algorithm == "adaptive"
            else ()
        )
        negative = (x < 0) != (y < 0)
        result = self._multiply(abs(x), abs(y), algorithm)
        return -result if negative else result

    def _multiply(self, x: int, y: int, algorithm: str) -> int:
        if not x or not y:
            return 0
        key = (x, y) if x <= y else (y, x)
        if key in self._cache:
            self.hits += 1
            self._cache.move_to_end(key)
            return self._cache[key]
        size, large = sorted((self._digits(x), self._digits(y)))
        if size <= max(self.cutoff, 8) or algorithm == "schoolbook":
            product = x * y
        else:
            arity, width = (2, size // 2)
            if algorithm == "adaptive":
                arity, width = self._choose(x, y, size, large)
            elif algorithm == "toom3" and 2 * ((large + 2) // 3) < size:
                arity, width = 3, (large + 2) // 3
            if arity == 3:  # noqa: PLR2004
                self.toom_nodes += 1
                product = self._toom3(x, y, width, algorithm)
            else:
                base = self.radix**width
                x1, x0 = divmod(x, base)
                y1, y0 = divmod(y, base)
                low = self._multiply(x0, y0, algorithm)
                high = self._multiply(x1, y1, algorithm)
                middle = self._multiply(x0 + x1, y0 + y1, algorithm) - low - high
                product = high * base * base + middle * base + low
        if self.capacity:
            self._cache[key] = product
            if len(self._cache) > self.capacity:
                self._cache.popitem(last=False)
        return product

    def _toom3(self, x: int, y: int, width: int, algorithm: str) -> int:
        base = int(self.radix**width)
        x2, rem = divmod(x, base * base)
        x1, x0 = divmod(rem, base)
        y2, rem = divmod(y, base * base)
        y1, y0 = divmod(rem, base)

        def signed(a: int, b: int) -> int:
            value = self._multiply(abs(a), abs(b), algorithm)
            return -value if (a < 0) != (b < 0) else value

        p0 = signed(x0, y0)
        p1 = signed(x0 + x1 + x2, y0 + y1 + y2)
        pn = signed(x0 - x1 + x2, y0 - y1 + y2)
        p2 = signed(x0 + 2 * x1 + 4 * x2, y0 + 2 * y1 + 4 * y2)
        p4 = signed(x2, y2)
        c2 = (p1 + pn) // 2 - p0 - p4
        t = (p1 - pn) // 2
        c3 = ((p2 - p0 - 16 * p4) // 2 - 2 * c2 - t) // 3
        c1 = t - c3
        return p0 + base * (c1 + base * (c2 + base * (c3 + base * p4)))


def multiply(x: int, y: int, *, radix: int, algorithm: str = "adaptive", cutoff: int = 32) -> int:
    """Multiply signed integers in an isolated radix session."""
    return RadixSession(radix, cutoff=cutoff).multiply(x, y, algorithm=algorithm)


def multiply_packed(  # noqa: PLR0913
    x: tuple[int, ...],
    y: tuple[int, ...],
    *,
    radix: int,
    algorithm: str = "karatsuba",
    cutoff: int = 2,
    bits: int = 32,
) -> tuple[int, ...]:
    """Multiply packed limbs using the optional native extension."""
    base, exponent = pack_parameters(radix, bits)
    if not exponent:
        msg = "radix does not fit the selected packed limb"
        raise ValueError(msg)
    if cutoff < 1 or algorithm not in {"schoolbook", "karatsuba", "toom3", "adaptive"}:
        msg = "invalid packed algorithm or cutoff"
        raise ValueError(msg)
    if _native is not None:
        return tuple(_native.multiply(x, y, base, cutoff, algorithm, bits))
    left, right = unpack(x, radix, bits), unpack(y, radix, bits)
    result = multiply(left, right, radix=base, algorithm=algorithm, cutoff=cutoff)
    return pack(result, radix, bits)


class PackedSession:
    """Own a single radix, limb representation and exact adaptive product cache."""

    def __init__(
        self, radix: int, *, bits: int = 32, capacity: int = 128, cutoff: int = 12
    ) -> None:
        """Configure an aligned split cutoff measured in packed limbs."""
        base, size = pack_parameters(radix, bits)
        if not size or not 0 <= capacity <= 1024 or not 1 <= cutoff <= (1 << 32) - 1:  # noqa: PLR2004
            msg = "invalid packed radix, capacity or cutoff"
            raise ValueError(msg)
        self._radix, self._bits, self._base, self._cutoff = radix, bits, base, cutoff
        self._session = _native.create_cache(base, bits, capacity) if _native else None
        self._fallback = RadixSession(base, capacity=capacity, cutoff=cutoff)

    def product(self, x: tuple[int, ...], y: tuple[int, ...]) -> tuple[int, ...]:
        """Reuse complete unsigned magnitudes inside this context only."""
        if _native:
            return tuple(
                _native.multiply(
                    x, y, self._base, self._cutoff, "adaptive", self._bits, self._session
                )
            )
        value = self._fallback.multiply(
            unpack(x, self._radix, self._bits), unpack(y, self._radix, self._bits)
        )
        return pack(value, self._radix, self._bits)

    def multiply(self, x: int, y: int) -> int:
        """Convert signed integers at the call boundaries."""
        limbs = self.product(
            pack(abs(x), self._radix, self._bits), pack(abs(y), self._radix, self._bits)
        )
        value = unpack(limbs, self._radix, self._bits)
        return -value if (x < 0) != (y < 0) else value

    def stats(self) -> dict[str, int]:
        """Report counters for this session."""
        if _native:
            return dict(_native.stats(self._session))
        return {"hits": self._fallback.hits, "shifted": self._fallback.shifts}
