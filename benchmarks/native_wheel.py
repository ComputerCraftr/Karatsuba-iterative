"""Benchmark an installed native wheel from outside its source checkout."""

from __future__ import annotations

import argparse
import importlib.util
import json
import operator
import platform
import random
import sys
import time
from pathlib import Path
from typing import Any

SIZES = (
    128,
    256,
    512,
    1023,
    1024,
    1025,
    1536,
    2047,
    2048,
    2049,
    4096,
    8192,
    16384,
    32768,
    65535,
    65536,
    65537,
    131072,
    262144,
)
ALGORITHMS = ("schoolbook", "karatsuba", "toom3", "toom4", "adaptive")


def operands(bits: int, seed: int, ratio: int = 1) -> tuple[int, int]:
    """Build reproducible signed operands of the requested lengths."""
    rng = random.Random(seed)
    short = bits // ratio
    return -(rng.getrandbits(bits) | (1 << (bits - 1))), rng.getrandbits(short) | (1 << (short - 1))


def rotated(items: tuple[str, ...], seed: int, trial: int, *, reverse: bool) -> list[str]:
    """Balance ordering over a full cycle and reverse it in the second pass."""
    order = list(items)
    random.Random(seed).shuffle(order)
    if reverse:
        order.reverse()
    shift = trial % len(order)
    return order[shift:] + order[:shift]


def shared_cases(
    seed: int, bits: int = 12288
) -> list[tuple[str, tuple[int, int], tuple[int, int], bool]]:
    """Construct distinct signed and swapped roots with selected shared blocks."""
    rng = random.Random(seed)
    result = []
    for label, ratio in (
        ("low", 1),
        ("high", 1),
        ("midpoint", 1),
        ("no-share", 1),
        ("2to1", 2),
        ("4to1", 4),
        ("saturated", 1),
        ("frozen", 1),
        ("fixed-operand", 1),
        ("sparse", 1),
        ("repeating", 1),
        ("interior", 1),
    ):
        short = bits // ratio
        a = rng.getrandbits(bits) | (1 << (bits - 1))
        b = rng.getrandbits(short) | (1 << (short - 1))
        c = rng.getrandbits(bits) | (1 << (bits - 1))
        d = rng.getrandbits(short) | (1 << (short - 1))
        if label == "sparse":
            a = (1 << (bits - 1)) | (1 << (bits // 3)) | 1
            b = (1 << (short - 1)) | (1 << (short // 3)) | 3
        if label == "repeating":
            a = int("a5" * (bits // 8), 16)
            b = int("d3" * (short // 8), 16)
        if label == "fixed-operand":
            d = a
        if label not in {"no-share", "saturated", "fixed-operand"}:
            width = short // (2 if label in {"midpoint", "2to1", "4to1"} else 3)
            if label == "high":
                a_hi, b_hi = a >> (bits - width), b >> (short - width)
                c = (c & ((1 << (bits - width)) - 1)) | (a_hi << (bits - width))
                d = (d & ((1 << (short - width)) - 1)) | (b_hi << (short - width))
            else:
                offset = short // 3 if label == "interior" else 0
                mask = ((1 << width) - 1) << offset
                c, d = (c & ~mask) | (a & mask), (d & ~mask) | (b & mask)
        result.append((label, (-a, b), (d, -c), label == "saturated"))
    return result


def session_pair(  # noqa: PLR0913
    native: Any,  # noqa: ANN401
    first: tuple[int, int],
    second: tuple[int, int],
    *,
    width: int,
    floor: int,
    cutoff: int,
    capacity: int,
    seed: int,
    saturated: bool,
    opaque: bool,
    frozen: bool = False,
) -> dict[str, Any]:
    """Time real priming and a distinct second product with conversion costs."""
    session = native.Session(bits=width, floor=floor, cutoff=cutoff, capacity=capacity)
    setup_start = time.perf_counter_ns()
    if saturated:
        rng = random.Random(seed + 9999)
        for _ in range(capacity):
            x = rng.getrandbits(512) | (1 << 511)
            y = rng.getrandbits(512) | (1 << 511)
            session.multiply(x, y)
    setup_ns = time.perf_counter_ns() - setup_start
    before = session.stats()
    if saturated and before.get("entries") != capacity:
        message = "Saturation fixture failed to fill the cache"
        raise AssertionError(message)
    samples = []
    for index, (x, y) in enumerate((first, second)):
        if index == 1 and frozen:
            session.freeze()
        if opaque:
            start = time.perf_counter_ns()
            px, py = session.pack(x), session.pack(y)
            packed = time.perf_counter_ns()
            value = session.product(px, py)
            multiplied = time.perf_counter_ns()
            result = int(value)
            end = time.perf_counter_ns()
        else:
            start = packed = time.perf_counter_ns()
            result = session.multiply(x, y)
            end = multiplied = time.perf_counter_ns()
        assert result == x * y
        samples.append(
            {
                "pack_ns": packed - start,
                "multiply_ns": multiplied - packed,
                "unpack_ns": end - multiplied,
                "total_ns": end - start,
                "stats": session.stats(),
            }
        )
    if frozen and samples[1]["stats"].get("writes") != samples[0]["stats"].get("writes"):
        message = "Frozen cache admitted new entries"
        raise AssertionError(message)
    return {
        "setup_ns": setup_ns,
        "initial_stats": before,
        "calls": samples,
        "total_ns": sum(item["total_ns"] for item in samples),
    }


def control_pair(  # noqa: PLR0913
    native: Any,  # noqa: ANN401
    package: Any,  # noqa: ANN401
    first: tuple[int, int],
    second: tuple[int, int],
    *,
    width: int,
    cutoff: int,
    mode: str,
) -> dict[str, Any]:
    """Time matching controls on the same two signed products."""
    cache = package.MemoCache(cutoff_bits=cutoff)
    samples = []
    for x, y in (first, second):
        if mode == "python":
            start = time.perf_counter_ns()
            result = x * y
            end = time.perf_counter_ns()
        elif mode == "fixed-python":
            start = time.perf_counter_ns()
            result = package.karatsuba_multiply_iterative(x, y, cutoff_bits=cutoff)
            end = time.perf_counter_ns()
        elif mode == "recursive-python":
            start = time.perf_counter_ns()
            result = package.adaptive_multiply_recursive(x, y, cache)
            end = time.perf_counter_ns()
        else:
            start = time.perf_counter_ns()
            result = native.multiply(x, y, bits=width, cutoff=cutoff)
            end = time.perf_counter_ns()
        assert result == x * y
        samples.append({"multiply_ns": end - start})
    return {"calls": samples, "total_ns": sum(item["multiply_ns"] for item in samples)}


def main() -> None:  # noqa: C901, PLR0912, PLR0915
    """Record raw arithmetic and session timings from the imported wheel."""
    import karatsuba  # noqa: PLC0415
    from karatsuba import native  # noqa: PLC0415

    extension = getattr(native, "_native", None)
    if extension is None:
        message = "Native extension is unavailable"
        raise RuntimeError(message)
    package_path = Path(karatsuba.__file__).resolve()
    source_root = Path(__file__).resolve().parent.parent
    if package_path.is_relative_to(source_root):
        message = "Benchmark must import the installed wheel outside the source checkout"
        raise RuntimeError(message)
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--sizes", nargs="+", type=int, default=list(SIZES))
    parser.add_argument("--seeds", nargs="+", type=int, default=[17001, 17002, 17003])
    parser.add_argument("--trials", type=int, default=24)
    parser.add_argument("--cutoff", type=int, default=1024)
    parser.add_argument("--floors", nargs="+", type=int, default=[256, 1024])
    parser.add_argument("--max-fixed-bits", type=int, default=8192)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--capacity", type=int, default=256)
    args = parser.parse_args()
    path = Path(args.output)
    if path.exists():
        raise FileExistsError(path)
    if not __debug__:
        message = "Assertions must be enabled"
        raise RuntimeError(message)
    rows: list[dict[str, Any]] = []
    for bits in args.sizes:
        for seed in args.seeds:
            for ratio in (1, 2, 4):
                x, y = operands(bits, seed, ratio)
                for width in (32, 64):
                    arms = ("python", "fixed-python", "recursive-python", *ALGORITHMS)
                    samples: dict[str, list[int]] = {arm: [] for arm in arms}
                    for trial in range(args.trials):
                        for arm in rotated(arms, seed, trial, reverse=args.reverse):
                            if bits > args.max_fixed_bits and arm in {
                                "schoolbook",
                                "karatsuba",
                                "toom3",
                                "toom4",
                                "fixed-python",
                                "recursive-python",
                            }:
                                continue
                            if arm == "python":
                                start = time.perf_counter_ns()
                                result = operator.mul(x, y)
                                end = time.perf_counter_ns()
                            elif arm == "fixed-python":
                                start = time.perf_counter_ns()
                                result = karatsuba.karatsuba_multiply_iterative(
                                    x, y, cutoff_bits=args.cutoff
                                )
                                end = time.perf_counter_ns()
                            elif arm == "recursive-python":
                                cache = karatsuba.MemoCache(cutoff_bits=args.cutoff)
                                start = time.perf_counter_ns()
                                result = karatsuba.adaptive_multiply_recursive(x, y, cache)
                                end = time.perf_counter_ns()
                            else:
                                start = time.perf_counter_ns()
                                result = native.multiply(
                                    x, y, bits=width, algorithm=arm, cutoff=args.cutoff
                                )
                                end = time.perf_counter_ns()
                            assert result == x * y
                            samples[arm].append(end - start)
                    rows.append(
                        {
                            "kind": "independent",
                            "bits": bits,
                            "ratio": ratio,
                            "seed": seed,
                            "radix_bits": width,
                            "samples_ns": samples,
                        }
                    )
                    for floor in args.floors:
                        records = []
                        for _ in range(args.trials):
                            session = native.Session(bits=width, floor=floor, cutoff=args.cutoff)
                            start = time.perf_counter_ns()
                            px = session.pack(x)
                            py = session.pack(y)
                            packed = time.perf_counter_ns()
                            raw = session.product(px, py)
                            product = time.perf_counter_ns()
                            value = int(raw)
                            unpacked = time.perf_counter_ns()
                            assert value == x * y
                            integer_start = time.perf_counter_ns()
                            value2 = session.multiply(x, y)
                            integer_end = time.perf_counter_ns()
                            assert value2 == x * y
                            records.append(
                                {
                                    "pack_ns": packed - start,
                                    "opaque_ns": product - packed,
                                    "unpack_ns": unpacked - product,
                                    "integer_warm_ns": integer_end - integer_start,
                                    "stats": session.stats(),
                                }
                            )
                        rows.append(
                            {
                                "kind": "session-exact",
                                "bits": bits,
                                "ratio": ratio,
                                "seed": seed,
                                "radix_bits": width,
                                "floor": floor,
                                "trials": records,
                            }
                        )
    for seed in args.seeds:
        paired = shared_cases(seed)
        spec = importlib.util.spec_from_file_location(
            "native_cases", Path(__file__).with_name("native_cases.py")
        )
        if spec is None or spec.loader is None:
            message = "Missing descendant fixture"
            raise RuntimeError(message)
        fixture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fixture)
        extra = fixture.descendant(seed)
        paired.append(("descendant", extra.first, extra.second, False))
        for label, first, second, saturated in paired:
            actual_bits = abs(first[0]).bit_length()
            for width in (32, 64):
                for floor in args.floors:
                    modes = (
                        "integer",
                        "opaque",
                        "python",
                        "fixed-python",
                        "recursive-python",
                        "native-single",
                    )
                    pair_samples: dict[str, list[dict[str, Any]]] = {mode: [] for mode in modes}
                    for trial in range(args.trials):
                        for mode in rotated(modes, seed, trial, reverse=args.reverse):
                            if mode in {"integer", "opaque"}:
                                record = session_pair(
                                    native,
                                    first,
                                    second,
                                    width=width,
                                    floor=floor,
                                    cutoff=args.cutoff,
                                    capacity=args.capacity,
                                    seed=seed + trial,
                                    saturated=saturated,
                                    opaque=mode == "opaque",
                                    frozen=label == "frozen",
                                )
                            else:
                                record = control_pair(
                                    native,
                                    karatsuba,
                                    first,
                                    second,
                                    width=width,
                                    cutoff=args.cutoff,
                                    mode=mode,
                                )
                            pair_samples[mode].append(record)
                    rows.append(
                        {
                            "kind": "paired",
                            "label": label,
                            "bits": actual_bits,
                            "seed": seed,
                            "radix_bits": width,
                            "floor": floor,
                            "capacity": args.capacity,
                            "samples": pair_samples,
                        }
                    )
    command = ["python", "benchmarks/native_wheel.py", *sys.argv[1:]]
    for index, argument in enumerate(command):
        if argument == "--output":
            command[index + 1] = path.name
        elif argument.startswith("--output="):
            command[index] = "--output=" + path.name
    path.write_text(
        json.dumps(
            {
                "revision": args.revision,
                "python": sys.version,
                "platform": platform.platform(),
                "package_file": Path(karatsuba.__file__).name,
                "native_file": Path(native.__file__).name,
                "extension_file": Path(extension.__file__).name,
                "max_fixed_bits": args.max_fixed_bits,
                "command": command,
                "rows": rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
