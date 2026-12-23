"""Measure aligned fixed, adaptive and conversion-inclusive radix products."""

import csv
import random
import sys
from importlib import import_module
from time import perf_counter_ns

from karatsuba import native, radix

type Limbs = tuple[int, ...]


def warm(base: int, bits: int, rng: random.Random) -> tuple[int, ...]:
    """Prime via a real balanced product, then change both roots and signs."""
    packed, _ = radix.pack_parameters(base, bits)
    session = radix.PackedSession(base, bits=bits, cutoff=12)
    low = packed**12
    x, y = (rng.randrange(packed**35, packed**36) for _ in range(2))
    a, b = (rng.randrange(packed**17, packed**18) * low + v % low for v in (x, y))
    start = perf_counter_ns()
    first = session.multiply(x, -y)
    middle = perf_counter_ns()
    second = session.multiply(-b, a)
    end = perf_counter_ns()
    assert first == -x * y
    assert second == -a * b
    stats = session.stats()
    assert stats["prior_hits"]
    assert stats["shifted"]
    return middle - start, end - middle, stats["prior_hits"], stats["shifted"]


def main() -> None:  # noqa: C901, PLR0912
    """Rotate the same operands across public APIs, including packing and unpacking."""
    import_module("karatsuba._radix")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        ["base", "width", "packed", "bits", "trial", "mode", "ns", "call2_ns", "hits", "shifted"]
    )
    for base in (3, 7, 10, 12, 10**9, 10**18):
        for width in (32, 64):
            packed, digits = radix.pack_parameters(base, width)
            if not digits:
                continue
            rng = random.Random(17001)
            for trial in range(7):
                t1, t2, hits, shifted = warm(base, width, rng)
                writer.writerow(
                    [base, width, packed, "", trial, "pair", t1 + t2, t2, hits, shifted]
                )
            for bits in (1024, 4096, 16384):
                rng = random.Random(bits)
                for trial in range(7):
                    x, y = (rng.getrandbits(bits) | (1 << (bits - 1)) for _ in range(2))
                    px, py = radix.pack(x, base, width), radix.pack(y, base, width)
                    modes = [
                        "python",
                        "binary-k",
                        "binary-adaptive",
                        "py-karatsuba",
                        "py-toom3",
                        "py-adaptive",
                        "karatsuba",
                        "toom3",
                        "adaptive",
                        "full-karatsuba",
                        "full-adaptive",
                        "schoolbook",
                    ]
                    for mode in modes[trial:] + modes[:trial]:
                        full = mode.startswith("full-")
                        algorithm = mode.removeprefix("full-")
                        limbs: Limbs | None = None
                        start = perf_counter_ns()
                        if mode == "python":
                            result = x * y
                        elif mode.startswith("binary-"):
                            result = native.multiply(
                                x,
                                y,
                                bits=width,
                                algorithm="karatsuba" if mode == "binary-k" else "adaptive",
                                cutoff=width * 12,
                            )
                        elif mode.startswith("py-"):
                            result = radix.multiply(
                                x, y, radix=packed, cutoff=12, algorithm=mode[3:]
                            )
                        else:
                            a, b = (
                                (radix.pack(x, base, width), radix.pack(y, base, width))
                                if full
                                else (px, py)
                            )
                            limbs = radix.multiply_packed(
                                a, b, radix=base, bits=width, algorithm=algorithm, cutoff=12
                            )
                            if full:
                                result = radix.unpack(limbs, base, width)
                        elapsed = perf_counter_ns() - start
                        if limbs is not None and not full:
                            result = radix.unpack(limbs, base, width)
                        assert result == x * y
                        writer.writerow(
                            [base, width, packed, bits, trial, mode, elapsed, "", "", ""]
                        )


if __name__ == "__main__":
    main()
