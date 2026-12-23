# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Compute signed substitution products in packed digit space."""

from dataclasses import dataclass
from importlib import import_module
from operator import index
from typing import TYPE_CHECKING, Any

from karatsuba.radix import pack_parameters

if TYPE_CHECKING:
    from collections.abc import Sequence

    from karatsuba.morphism import Morphism

try:
    _dag: Any = import_module("karatsuba._dag")
except ImportError:
    _dag = None

type Word = tuple[int, ...]
type Layer = list[tuple[Word, int]]


@dataclass(frozen=True, slots=True, weakref_slot=True)
class PackedResult:
    """Keep exact input digit length independent from product limb count."""

    limbs: Word
    length: int
    packed_base: int
    negative: bool

    def __int__(self) -> int:
        """Convert a packed result with a balanced tree at the output boundary."""
        if _dag is not None and self.packed_base == 1 << 31:
            value = int(_dag.unpack31(self.limbs))
            return -value if self.negative else value
        layer = list(self.limbs)
        power = self.packed_base
        while len(layer) > 1:
            if len(layer) % 2:
                layer.append(0)
            layer = [layer[i] + layer[i + 1] * power for i in range(0, len(layer), 2)]
            if len(layer) > 1:
                power *= power
        return (-1 if self.negative else 1) * (layer[0] if layer else 0)


def _add(out: list[int], source: Word, offset: int, scalar: int, base: int) -> None:
    if not scalar or not source:
        return
    carry = 0
    if len(out) < offset:
        out.extend([0] * (offset - len(out)))
    for i, limb in enumerate(source, offset):
        if i == len(out):
            out.append(0)
        carry, out[i] = divmod(limb * scalar + carry + out[i], base)
    j = offset + len(source)
    while carry:
        if j == len(out):
            out.append(0)
        carry, out[j] = divmod(out[j] + carry, base)
        j += 1


def _python(  # noqa: PLR0913, PLR0917
    base: int,
    depth: int,
    scalar: Word,
    seed: Word,
    rules: tuple[Word, ...],
    coding: Word,
    size: int,
) -> tuple[Word, int]:
    packed = base**size
    layer: Layer = []
    for digit in coding:
        initial: list[int] = []
        _add(initial, scalar, 0, digit, packed)
        layer.append((tuple(initial), 1))

    def join(symbols: Word) -> tuple[Word, int]:
        result: list[int] = []
        length = 0
        for symbol in reversed(symbols):
            value, digits = layer[symbol]
            offset, remainder = divmod(length, size)
            _add(result, value, offset, base**remainder, packed)
            length += digits
        return tuple(result), length

    for _ in range(depth):
        layer = [join(rule) for rule in rules]
    return join(seed)


@dataclass(frozen=True, slots=True)
class Prepared:
    """A packed scalar and a compact reachable rule table, independent of depth."""

    base: int
    size: int
    limbs: Word
    negative: bool
    seed: Word
    rules: tuple[Word, ...]
    coding: Word

    def run(self, depth: int, *, native: bool = True) -> PackedResult:
        """Evaluate with no integer input or output conversion."""
        depth = index(depth)
        if depth < 0:
            msg = "negative depth"
            raise ValueError(msg)
        args = (self.base, depth, self.limbs, self.seed, self.rules, self.coding)
        if native and _dag is not None and self.size == pack_parameters(self.base)[1]:
            result, length = _dag.run(*args)
        else:
            result, length = _python(*args, self.size)
        return PackedResult(result, length, self.base**self.size, self.negative and bool(result))


def _encode(magnitude: int, base: int) -> Word:
    if _dag is not None and base == 1 << 31:
        return tuple(_dag.pack31(magnitude))
    # Split by successively squared powers only at the integer input boundary.
    powers = []
    power = base
    while magnitude >= power:
        powers.append(power)
        power *= power
    layer = [magnitude]
    for power in reversed(powers):
        layer = [part for x in layer for part in reversed(divmod(x, power))]
    while layer and not layer[-1]:
        layer.pop()
    return tuple(layer)


def prepare(
    morphism: Morphism, word: Sequence[int], scalar: int, *, limb_digits: int | None = None
) -> Prepared:
    """Encode reachable rules and the input scalar once."""
    scalar = index(scalar)
    base = index(morphism.base)
    size = max(1, pack_parameters(base)[1]) if limb_digits is None else index(limb_digits)
    if size < 1:
        msg = "positive packing width required"
        raise ValueError(msg)
    packed = base**size
    symbols = list(dict.fromkeys(word))
    ids = {symbol: i for i, symbol in enumerate(symbols)}
    coding: list[int] = []
    rules = []
    for symbol in symbols:
        mapping = morphism.coding
        if mapping is not None and symbol not in mapping:
            msg = "unknown symbol"
            raise ValueError(msg)
        digit = index(symbol if mapping is None else mapping[symbol])
        if not 0 <= digit < base:
            msg = "invalid digit"
            raise ValueError(msg)
        coding.append(digit)
        children = morphism.rules.get(symbol, (symbol,))
        for child in children:
            if child not in ids:
                ids[child] = len(symbols)
                symbols.append(child)
        rules.append(tuple(ids[c] for c in children))
    limbs = _encode(abs(scalar), packed)
    return Prepared(
        base,
        size,
        tuple(limbs),
        scalar < 0,
        tuple(ids[c] for c in word),
        tuple(rules),
        tuple(coding),
    )


def evaluate(
    morphism: Morphism, word: Sequence[int], depth: int, scalar: int, *, native: bool = True
) -> PackedResult:
    """Multiply a coded MSB-first substitution word, leaving the result packed."""
    return prepare(morphism, word, scalar).run(depth, native=native)
