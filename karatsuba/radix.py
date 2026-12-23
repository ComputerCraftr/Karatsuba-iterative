# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Multiplication at runtime radix-aligned split positions."""

from __future__ import annotations

from collections import OrderedDict

_MIN_RADIX = 2
_PACKED_BITS = 32


def pack_parameters(radix: int, bits: int = 32) -> tuple[int, int]:
    """Return the largest power of radix fitting in an unsigned limb."""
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
        self.radix = radix
        self.capacity = capacity
        self.cutoff = cutoff
        self._cache: OrderedDict[tuple[int, int], int] = OrderedDict()

    def clear(self) -> None:
        """Discard cached products."""
        self._cache.clear()

    def _digits(self, value: int) -> int:
        count = 0
        while value:
            value //= self.radix
            count += 1
        return count

    def multiply(self, x: int, y: int, *, algorithm: str = "adaptive") -> int:
        """Multiply signed integers using radix-aligned Karatsuba splits."""
        if algorithm not in {"adaptive", "karatsuba", "toom3", "schoolbook"}:
            msg = "unsupported radix algorithm"
            raise ValueError(msg)
        negative = (x < 0) != (y < 0)
        result = self._multiply(abs(x), abs(y), algorithm)
        return -result if negative else result

    def _multiply(self, x: int, y: int, algorithm: str) -> int:
        if not x or not y:
            return 0
        key = (x, y) if x <= y else (y, x)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        size = min(self._digits(x), self._digits(y))
        if size <= max(self.cutoff, 8) or algorithm == "schoolbook":
            product = x * y
        elif algorithm == "toom3" and size >= 3:  # noqa: PLR2004
            product = self._toom3(x, y, size, algorithm)
        else:
            base = self.radix ** (size // 2)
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

    def _toom3(self, x: int, y: int, size: int, algorithm: str) -> int:
        width = (max(self._digits(x), self._digits(y)) + 2) // 3
        # Very uneven operands use Karatsuba to ensure each child shrinks.
        if 2 * width >= size:
            return self._multiply(x, y, "karatsuba")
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
    from karatsuba import _radix  # type: ignore[attr-defined]  # noqa: PLC0415

    if bits != _PACKED_BITS:
        msg = "native radix currently supports 32-bit limbs only"
        raise ValueError(msg)
    base, exponent = pack_parameters(radix, bits)
    if not exponent:
        msg = "radix does not fit a 32-bit packed limb"
        raise ValueError(msg)
    return tuple(_radix.multiply(x, y, base, cutoff, algorithm))
