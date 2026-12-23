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
    """Hold an immutable packed native value and its owning session."""

    __slots__ = ("_owner", "_packed", "_value")

    _owner: Session | None
    _packed: object
    _value: int

    def __setattr__(self, name: str, value: object) -> None:
        """Prevent changes to packed values."""
        msg = "BigInt values are immutable"
        raise AttributeError(msg)

    def __delattr__(self, name: str) -> None:
        """Prevent deletion of packed state."""
        msg = "BigInt values are immutable"
        raise AttributeError(msg)

    def __init__(self, value: int, owner: Session | None = None, packed: object = None) -> None:
        """Initialize a packed value."""
        object.__setattr__(self, "_owner", owner)
        object.__setattr__(self, "_packed", packed)
        object.__setattr__(self, "_value", value)

    def __int__(self) -> int:
        """Return the signed integer value."""
        if self._owner is not None and _native is not None:
            return int(_native.integer(self._owner._session, self._packed))
        return self._value

    def limb_count(self) -> int:
        """Return the number of native binary limbs."""
        if self._owner is not None and _native is not None:
            return _native.limb_count(self._owner._session, self._packed)
        bits = self._owner._bits if self._owner is not None else 64
        return (abs(self._value).bit_length() + bits - 1) // bits

    def storage_bytes(self) -> int:
        """Return the bytes held by the packed allocation."""
        if self._owner is not None and _native is not None:
            return _native.storage_bytes(self._owner._session, self._packed)
        bits = self._owner._bits if self._owner is not None else 64
        return self.limb_count() * (bits // 8)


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
        min_work: int = 0,
        gate_root_limbs: bool = False,
        direct_limb: bool = False,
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
            or not 0 <= min_work <= (1 << 64) - 1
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
                min_work,
                gate_root_limbs,
                direct_limb,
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

    def from_limbs(
        self,
        limbs: tuple[int, ...],
        packed_base: int,
        negative: bool = False,  # noqa: FBT001, FBT002
    ) -> BigInt:
        """Import little-endian limbs in the given packed base."""
        if not 2 <= packed_base <= _MAX_UNSIGNED:  # noqa: PLR2004
            msg = "invalid packed base"
            raise ValueError(msg)
        if _native:
            return BigInt(0, self, _native.from_limbs(self._session, limbs, packed_base, negative))
        value = 0
        for limb in reversed(limbs):
            if not isinstance(limb, int) or not 0 <= limb < packed_base:
                msg = "limb outside packed base"
                raise ValueError(msg)
            value = value * packed_base + limb
        return BigInt(-value if negative else value, self)

    def product_view(self, x: BigInt, y: BigInt) -> BigInt:
        """Reuse an immutable cached product when available."""
        if x._owner is not self or y._owner is not self:
            msg = "operands must belong to this session"
            raise ValueError(msg)
        if _native:
            return BigInt(0, self, _native.product_view(self._session, x._packed, y._packed))
        return BigInt(int(x) * int(y), self)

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
