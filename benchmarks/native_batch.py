"""Compare fixed-operand batches across installed public wheel boundaries."""

import argparse
import json
import random
import sys
from pathlib import Path
from time import perf_counter_ns

from karatsuba import native


def trial(bits: int, floor: int, seed: int, mode: str) -> dict[str, object]:
    """Run eight distinct signed products. Include every conversion in total time."""
    rng = random.Random(seed)
    a = -(rng.getrandbits(bits) | (1 << (bits - 1)))
    partners = [rng.getrandbits(bits) | (1 << (bits - 1)) for _ in range(8)]
    expected = [a * b for b in partners]
    cache = native.Session(floor=floor, capacity=256, max_bytes=65536)
    start = perf_counter_ns()
    if mode == "packed":
        fixed = cache.pack(a)
        values = [cache.pack(b) for b in partners]
        packed = perf_counter_ns()
        raw = [cache.product(fixed, b) for b in values]
        computed = perf_counter_ns()
        products = [int(v) for v in raw]
    else:
        packed = start
        if mode == "session":
            products = [cache.multiply(a, b) for b in partners]
        elif mode == "stateless":
            products = [native.multiply(a, b) for b in partners]
        else:
            products = [a * b for b in partners]
        computed = perf_counter_ns()
    end = perf_counter_ns()
    assert products == expected
    stats = cache.stats()
    assert stats["root_hits"] == 0
    assert stats["retained_bytes"] <= 65536
    return {
        "bits": bits,
        "seed": seed,
        "floor": floor,
        "mode": mode,
        "pack_ns": packed - start,
        "product_ns": computed - packed,
        "unpack_ns": end - computed,
        "total_ns": end - start,
        "stats": stats,
    }


def main() -> None:
    """Rotate arms in both directions on one worker."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    if not native.Session().stats() or not __debug__:
        msg = "Run the installed extension with assertions enabled"
        raise RuntimeError(msg)
    modes = ["packed", "session", "stateless", "python"]
    rows: list[dict[str, object]] = []
    for bits in (1024, 4096, 16384, 65536):
        for floor in (256, 1024, 2048):
            for step in range(8):
                order = modes[step % 4 :] + modes[: step % 4]
                if step >= 4:
                    order.reverse()
                rows.extend(trial(bits, floor, 500 + step, m) for m in order)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump({"python": sys.version, "revision": args.revision, "rows": rows}, stream)


if __name__ == "__main__":
    main()
