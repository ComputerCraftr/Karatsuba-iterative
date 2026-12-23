# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Bounded owner-scoped interning of prepared substitution DAGs."""

from __future__ import annotations

import weakref
from collections import OrderedDict
from dataclasses import dataclass
from operator import index
from sys import getsizeof
from typing import TYPE_CHECKING

from karatsuba.packed_dag import PackedResult, Prepared, prepare

if TYPE_CHECKING:
    from collections.abc import Sequence

    from karatsuba.morphism import Morphism


def _integer_bytes(value: int) -> int:
    return getsizeof(value)


def _prepared_bytes(plan: Prepared, depth: int) -> int:
    numbers = [
        plan.base,
        plan.size,
        depth,
        int(plan.negative),
        *plan.limbs,
        *plan.seed,
        *plan.coding,
    ]
    for rule in plan.rules:
        numbers.extend(rule)
    # Charge repeated references conservatively, even for interned small ints.
    containers = (plan, plan.limbs, plan.seed, plan.coding, plan.rules, *plan.rules)
    return sum(map(getsizeof, containers)) + sum(_integer_bytes(value) for value in numbers)


@dataclass(slots=True)
class _State:
    size: int
    result: PackedResult | None = None
    token: weakref.ReferenceType[Token] | None = None


@dataclass(frozen=True, slots=True, weakref_slot=True, eq=False)
class Handle:
    """Immutable view whose packed result is evaluated on first resolution."""

    _plan: Prepared
    _depth: int
    _state: _State

    @property
    def packed(self) -> PackedResult:
        """Return the immutable packed result owned by this view."""
        result = self._state.result
        if result is None:
            message = "handle has not been resolved"
            raise RuntimeError(message)
        return result

    def __int__(self) -> int:
        """Convert the already resolved packed result to a signed integer."""
        return int(self.packed)


@dataclass(frozen=True, slots=True, weakref_slot=True, eq=False)
class Token:
    """Pin one handle for constant-time owner-checked lookup."""

    _owner: object
    _generation: int
    _handle: Handle


class DescriptorSession:
    """Intern exact prepared descriptors under bounded retained payload bytes."""

    def __init__(self, *, max_bytes: int, capacity: int) -> None:
        """Set retained payload-byte and cached-entry limits."""
        if max_bytes < 0 or capacity < 1:
            message = "max_bytes must be nonnegative and capacity must be positive"
            raise ValueError(message)
        self._max_bytes = max_bytes
        self._used = 0
        self._capacity = capacity
        self._owner = object()
        self._cache: OrderedDict[tuple[Prepared, int], Handle] = OrderedDict()
        self._frozen = False
        self._generation = 0
        self._tokens: dict[
            int, tuple[weakref.ReferenceType[Token], weakref.ReferenceType[Handle]]
        ] = {}
        self.hits = 0

    @property
    def max_bytes(self) -> int:
        """Return the immutable retained payload-byte limit."""
        return self._max_bytes

    @property
    def bytes_used(self) -> int:
        """Include cached and externally pinned prepared and result payloads."""
        return self._used

    def _reserve(self, size: int) -> None:
        while self._cache and self._used + size > self._max_bytes:
            self._cache.popitem(last=False)
        if self._used + size > self._max_bytes:
            message = "descriptor payload budget exceeded"
            raise MemoryError(message)

    def _result(self, plan: Prepared, depth: int, state: _State) -> PackedResult:
        if state.result is None:
            result = plan.run(depth)
            size = getsizeof(result) + getsizeof(result.limbs)
            size += sum(_integer_bytes(limb) for limb in result.limbs)
            size += (
                _integer_bytes(result.length)
                + _integer_bytes(result.packed_base)
                + getsizeof(result.negative)
            )
            self._reserve(size)
            self._used += size
            owner_ref = weakref.ref(self)

            def release_result() -> None:
                owner = owner_ref()
                if owner is not None:
                    owner._used -= size  # noqa: SLF001

            weakref.finalize(result, release_result)
            state.result = result
        return state.result

    def _token(self, handle: Handle) -> Token:
        reference = handle._state.token  # noqa: SLF001
        token = reference() if reference is not None else None
        if token is None:
            token = Token(self._owner, self._generation, handle)
            token_id = id(token)
            owner_ref = weakref.ref(self)

            def release_token(_reference: weakref.ReferenceType[Token]) -> None:
                owner = owner_ref()
                if owner is not None:
                    existing = owner._tokens.get(token_id)  # noqa: SLF001
                    if existing is not None and existing[0]() is None:
                        owner._tokens.pop(token_id, None)  # noqa: SLF001

            reference = weakref.ref(token, release_token)
            handle._state.token = reference  # noqa: SLF001
            self._tokens[token_id] = (reference, weakref.ref(handle))
        return token

    def intern(self, morphism: Morphism, seed: Sequence[int], depth: int, scalar: int) -> Token:
        """Prepare and intern a descriptor, checking full equality on each lookup."""
        depth = index(depth)
        if depth < 0:
            raise ValueError(depth)
        plan = prepare(morphism, seed, scalar)
        key = plan, depth
        handle = self._cache.get(key)
        if handle is not None:
            self.hits += 1
            self._cache.move_to_end(key)
            return self._token(handle)
        if self._frozen:
            message = "session is frozen"
            raise RuntimeError(message)
        size = _prepared_bytes(plan, depth)
        self._reserve(size)
        while len(self._cache) >= self._capacity:
            self._cache.popitem(last=False)
        state = _State(size)
        handle = Handle(plan, depth, state)
        self._used += size
        owner_ref = weakref.ref(self)

        def release() -> None:
            owner = owner_ref()
            if owner is not None:
                owner._used -= state.size  # noqa: SLF001

        weakref.finalize(handle, release)
        self._cache[key] = handle
        return self._token(handle)

    def resolve(self, token: Token) -> Handle:
        """Resolve an owner-valid token without hashing the descriptor again."""
        reference = self._tokens.get(id(token))
        if (
            reference is None
            or reference[0]() is not token
            or reference[1]() is not token._handle  # noqa: SLF001
            or token._owner is not self._owner  # noqa: SLF001
            or token._generation != self._generation  # noqa: SLF001
        ):
            message = "token belongs to another session"
            raise ValueError(message)
        handle = token._handle  # noqa: SLF001
        self._result(handle._plan, handle._depth, handle._state)  # noqa: SLF001
        return handle

    def clear(self) -> None:
        """Remove cached references while preserving externally pinned handles."""
        self._cache.clear()
        self._tokens.clear()
        self._generation += 1

    def freeze(self) -> None:
        """Permit existing lookups and token resolution but reject new entries."""
        self._frozen = True
