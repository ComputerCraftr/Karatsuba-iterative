# ruff: noqa: SLF001
# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Optional native multiplication with a portable Python fallback."""

from __future__ import annotations

_MAX_HASH_BITS = 64
_MAX_UNSIGNED = (1 << 32) - 1

try:
    import karatsuba._native as _native  # noqa: PLR0402
except ImportError:
    _native = None  # type: ignore[assignment]


class BigInt:
    """Hold a packed native value and its owning session."""

    def __init__(self, value: int, owner: Session | None = None, packed: object = None) -> None:
        """Initialize a packed value."""
        self._owner = owner
        self._packed = packed
        self._value = value

    def __int__(self) -> int:
        """Return the signed integer value."""
        if self._owner is not None and _native is not None:
            return int(_native.integer(self._owner._session, self._packed))
        return self._value


class Session:
    """Reuse a bounded native memo cache across multiplications."""

    def __init__(  # noqa: PLR0913
        self,
        *,
        bits: int = 64,
        capacity: int = 256,
        floor: int = 256,
        cutoff: int = 1024,
        hash_bits: int = 64,
        max_bytes: int = 8 * 1024 * 1024,
        min_admit_limbs: int = 0,
        admission: str = "Always",
        split: str = "AdaptiveMask",
        max_depth: int = 0,
    ) -> None:
        """Configure a bounded cache and limb width."""
        if bits not in (32, 64):
            msg = "bits must be 32 or 64"
            raise ValueError(msg)
        if admission not in {"Always", "DepthCapped", "SecondMiss", "ReadOnly"} or split not in {
            "Fixed",
            "ExactOnly",
            "AdaptiveMask",
        }:
            msg = "unknown admission or split policy"
            raise ValueError(msg)
        if (
            capacity < 0
            or max_bytes < 0
            or any(not 0 <= n <= _MAX_UNSIGNED for n in (floor, cutoff, min_admit_limbs, max_depth))
            or not 0 <= hash_bits <= _MAX_HASH_BITS
        ):
            msg = "invalid cache configuration"
            raise ValueError(msg)
        self._session = (
            _native.create(
                bits,
                capacity,
                floor,
                cutoff,
                hash_bits,
                max_bytes,
                min_admit_limbs,
                admission,
                split,
                max_depth,
            )
            if _native
            else None
        )
        self._bits = bits
        self._cutoff = cutoff

    def multiply(self, x: int, y: int) -> int:
        """Multiply two signed integers."""
        return _native.multiply(self._session, x, y, "adaptive") if _native else x * y

    def pack(self, value: int) -> BigInt:
        """Prepare an integer for a product call."""
        return BigInt(0, self, _native.pack(self._session, value)) if _native else BigInt(value)

    def product(self, x: BigInt, y: BigInt) -> BigInt:
        """Multiply two prepared values."""
        if _native and x._owner is self and y._owner is self:
            return BigInt(0, self, _native.product(self._session, x._packed, y._packed))
        return self.pack(self.multiply(int(x), int(y)))

    def stats(self) -> dict[str, int]:
        """Return cache counters."""
        return dict(_native.stats(self._session)) if _native else {}

    def freeze(self) -> None:
        """Disable new cache entries while retaining reads."""
        if _native:
            _native.freeze(self._session)

    def clear(self) -> None:
        """Discard cached products and statistics."""
        if _native:
            _native.clear(self._session)


def multiply(
    x: int,
    y: int,
    *,
    bits: int = 64,
    algorithm: str = "adaptive",
    cutoff: int = 1024,
) -> int:
    """Multiply signed integers with the selected algorithm."""
    if algorithm not in {"adaptive", "schoolbook", "karatsuba", "toom3", "toom4"}:
        msg = "unknown multiplication algorithm"
        raise ValueError(msg)
    if bits not in (32, 64) or not 0 <= cutoff <= _MAX_UNSIGNED:
        msg = "invalid limb width or cutoff"
        raise ValueError(msg)
    return _native.direct(x, y, bits, cutoff, algorithm) if _native else x * y
