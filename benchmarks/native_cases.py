"""Exact native descendant reuse from signed cold priming."""

import random
from typing import NamedTuple


class NativeCase(NamedTuple):
    """Signed inputs and the canonical target produced by the first call."""

    first: tuple[int, int]
    second: tuple[int, int]
    target: tuple[int, int]


def descendant(seed: int) -> NativeCase:
    """Place the uppermost 2017 bits in a child whose usual split is 1920."""
    rng = random.Random(seed)

    def pair() -> tuple[int, int, int]:
        first = rng.getrandbits(18401) | (1 << 18400)
        key = first >> 16384
        # The upper chunk is independent, while the low Toom chunk has
        # exactly 5700 bits. Its endpoints need a non-limb-aligned split.
        second = rng.getrandbits(18401) | (1 << 18400)
        second = (second >> 6144) << 6144
        low = (rng.getrandbits(5700 - 2017) | (1 << (5699 - 2017))) << 2017
        return first, second | low | key, key

    a, c, u = pair()
    b, d, v = pair()
    return NativeCase((-a, b), (d, -c), (min(u, v), max(u, v)))
