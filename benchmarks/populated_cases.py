"""Build paired workloads including an exact hit inside a Toom evaluation."""

import random

from benchmarks.cross_call import Case, make_case
from karatsuba import canonical_pair


def descendant_case(bits: int, seed: int) -> Case:
    """Put a real high-of-high Call 1 key inside Call 2's minus-one evaluation."""
    if bits not in {4096, 8192}:
        raise ValueError(bits)
    rng = random.Random(seed)
    shift = ((bits + 47) // 48) * 16
    high_bits = bits - 2 * shift
    inner_shift = ((high_bits + 47) // 48) * 16
    width = high_bits - 2 * inner_shift
    # The conventional split of this evaluation is narrower than the target.
    eval_bits = 3 * width - 96

    def operands() -> tuple[int, int, int]:
        first = rng.getrandbits(bits) | (1 << (bits - 1))
        key = first >> (bits - width)
        value = ((rng.getrandbits(eval_bits - width) << width) | key) | (1 << (eval_bits - 1))
        high = rng.getrandbits(high_bits) | (1 << (high_bits - 1))
        low = rng.getrandbits(shift - 2) | (1 << (shift - 2))
        # low - middle + high == value, with all three chunks in range.
        middle = low + high - value
        assert 0 < middle < 1 << shift
        second = low | (middle << shift) | (high << (2 * shift))
        return first, second, key

    a, c, u = operands()
    b, d, v = operands()
    return Case("descendant", (-a, b), (d, -c), canonical_pair(u, v))


def cases(bits: int, seed: int) -> list[Case]:
    """Use the existing matrix and extend the larger widths with nested reuse."""
    labels = ("low", "high", "off-center", "midpoint", "no-share")
    result = [make_case(bits, label, seed) for label in labels] if bits != 8192 else []
    if bits in {4096, 8192}:
        result.append(descendant_case(bits, seed))
    return result
