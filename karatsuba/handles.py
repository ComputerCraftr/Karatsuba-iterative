# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Constant-size identity keys for chains of immutable native values."""

from collections import OrderedDict
from dataclasses import dataclass
from operator import index
from sys import getsizeof
from typing import TYPE_CHECKING
from weakref import WeakValueDictionary, finalize, ref

from karatsuba.native import BigInt, Session

if TYPE_CHECKING:
    from karatsuba.descriptors import DescriptorSession, Handle, Token


@dataclass(frozen=True, slots=True, eq=False, weakref_slot=True, repr=False)
class Value:
    """An opaque integer that owns its native storage independently of the cache."""

    _number: BigInt
    _serial: int

    def __int__(self) -> int:
        """Materialize this signed value, including after eviction or owner deletion."""
        return int(self._number)


@dataclass(slots=True)
class _Budget:
    used: int = 0

    def release(self, cost: int) -> None:
        self.used -= cost


type _Key = tuple[str, int, int]


class HandleSession:
    """Intern exact values once and multiply by authenticated identities thereafter."""

    def __init__(
        self,
        *,
        max_bytes: int = 8 << 20,
        capacity: int = 256,
        descriptors: DescriptorSession | None = None,
    ) -> None:
        """Limit retained payloads, including storage pinned by callers."""
        if index(max_bytes) < 0 or index(capacity) <= 0:
            msg = "nonnegative byte limit and positive capacity required"
            raise ValueError(msg)
        self._limit = max_bytes
        self._capacity = capacity
        self._ledger = _Budget()
        self._next = 0
        self._live: WeakValueDictionary[int, Value] = WeakValueDictionary()
        self._cache: OrderedDict[_Key, Value] = OrderedDict()
        self._imports: dict[int, ref[Handle]] = {}
        self._engine = Session(capacity=0, direct_limb=True)
        self._descriptors = descriptors
        self._frozen = False
        self.hits = self.misses = self.evictions = 0

    @property
    def bytes_used(self) -> int:
        """Return charged packed allocations and integer key bytes."""
        return self._ledger.used

    def _evict(self) -> None:
        key = self._cache.popitem(last=False)[0]
        if key[0] == "descriptor":
            self._imports.pop(key[1], None)
        self.evictions += 1

    def _writable(self) -> None:
        if self._frozen:
            msg = "frozen session cannot admit a new value"
            raise RuntimeError(msg)

    def _store(self, key: _Key, number: BigInt) -> Value:
        cost = max(1, number.storage_bytes())
        if key[0] == "int":
            cost += getsizeof(key[1])
        if cost <= self._limit:
            while self._cache and (
                len(self._cache) >= self._capacity or self.bytes_used + cost > self._limit
            ):
                self._evict()
        if self.bytes_used + cost > self._limit:
            msg = "pinned or requested values exceed the payload budget"
            raise MemoryError(msg)
        self._next += 1
        value = Value(number, self._next)
        self._live[self._next] = value
        finalize(value, self._ledger.release, cost)
        self._ledger.used += cost
        self._cache[key] = value
        return value

    def intern(self, number: int) -> Value:
        """Require full signed integer equality at the interning boundary."""
        key = ("int", index(number), 0)
        known = self._cache.get(key)
        if known is not None:
            return known
        self._writable()
        return self._store(key, self._engine.pack(key[1]))

    def from_descriptor(self, token: Token) -> Value:
        """Transfer a packed DAG result directly from the bound descriptor session."""
        if self._descriptors is None:
            msg = "no descriptor session bound"
            raise ValueError(msg)
        handle = self._descriptors.resolve(token)
        identity = id(handle)
        key = ("descriptor", identity, 0)
        known = self._imports.get(identity)
        if known is not None and known() is handle:
            return self._cache[key]
        self._writable()
        packed = handle.packed
        number = self._engine.from_limbs(packed.limbs, packed.packed_base, packed.negative)
        result = self._store(key, number)
        self._imports[identity] = ref(handle)
        return result

    def product(self, left: Value, right: Value) -> Value:
        """Return a shared result on a hit, keeping misses in native storage."""
        a, b = left._serial, right._serial  # noqa: SLF001
        if self._live.get(a) is not left or self._live.get(b) is not right:
            msg = "foreign or cleared handle"
            raise ValueError(msg)
        key = ("pair", a, b) if a <= b else ("pair", b, a)
        known = self._cache.get(key)
        if known is not None:
            self.hits += 1
            return known
        self._writable()
        self.misses += 1
        result = self._engine.product(left._number, right._number)  # noqa: SLF001
        return self._store(key, result)

    def freeze(self) -> None:
        """Allow only lookups until the owner is discarded."""
        self._frozen = True

    def clear(self) -> None:
        """Invalidate inputs and drop cache ownership while retaining live charges."""
        self._cache.clear()
        self._imports.clear()
        self._live.clear()
        self._engine.clear()
