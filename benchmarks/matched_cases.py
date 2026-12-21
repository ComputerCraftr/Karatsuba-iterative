"""Preserve the populated-cache matrix and add separate control pairs."""

import random

from benchmarks.cross_call import Case
from benchmarks.populated_cases import cases as populated_cases
from karatsuba import canonical_pair


def _uneven(bits: int, ratio: int, seed: int) -> Case:
    """Share the natural low K2 block, keeping all other chunks independent."""
    rng = random.Random(seed + ratio)
    short = bits // ratio
    width = (short // 32) * 16
    mask = (1 << width) - 1

    def pair(size: int) -> tuple[int, int]:
        first = rng.getrandbits(size) | (1 << (size - 1)) | (1 << (width - 1))
        second = (rng.getrandbits(size) | (1 << (size - 1))) & ~mask
        return first, second | (first & mask)

    a, c = pair(bits)
    b, d = pair(short)
    return Case(f"{ratio}to1", (-a, b), (d, -c), canonical_pair(a & mask, b & mask))


def cases(bits: int, seed: int) -> list[Case]:
    """Keep the original cases first so controls can be excluded from aggregates."""
    result = populated_cases(bits, seed)
    if bits in {2048, 4096}:
        a, b = result[0].first
        result.append(Case("root-hit", (a, b), (b, -a), canonical_pair(abs(a), abs(b))))
        result.extend(_uneven(bits, ratio, seed) for ratio in (2, 4))
    return result
