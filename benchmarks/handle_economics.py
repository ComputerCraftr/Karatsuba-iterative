"""Compare full-key interning, prepared product reuse and explicit materialization."""

import csv
import random
import sys
from math import isqrt
from time import perf_counter_ns as now
from typing import TYPE_CHECKING

from karatsuba.descriptors import DescriptorSession
from karatsuba.handles import HandleSession
from karatsuba.morphism import Morphism
from karatsuba.native import Session

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import SupportsInt

type Row = tuple[str, int, int, int, str, int, int, int, int]


def timed(count: int, op: Callable[[], SupportsInt], expected: int) -> tuple[int, int, int]:
    """Hold all returned references through timing and time integer output separately."""
    start = now()
    views = [op() for _ in range(count)]
    finish = now()
    outputs = [int(view) for view in views]
    end = now()
    assert all(value == expected for value in outputs)
    return count, finish - start, end - finish


def raw(a: int, b: int, trial: int) -> list[Row]:
    """Use the same signs and widths across exact comparisons and identity arms."""
    rng = random.Random(131071 * trial + a * 4096 + b)
    x = -(rng.getrandbits(a * 64) | (1 << (a * 64 - 1)))
    y = rng.getrandbits(b * 64) | (1 << (b * 64 - 1))
    expected = x * y
    session = HandleSession()
    start = now()
    u, v = session.intern(x), session.intern(y)
    packed = now()
    z = session.product(u, v)
    end = now()
    assert int(z) == expected
    rows: list[Row] = []
    prefix = ("raw", a, b, trial)
    rows.append((*prefix, "intern", 1, packed - start, 0, session.bytes_used))
    rows.append((*prefix, "first", 1, end - packed, 0, session.bytes_used))
    engine = Session()
    p, q = engine.pack(x), engine.pack(y)
    assert int(engine.product(q, p)) == expected
    count = 64 if b < 2048 else 24
    operations: dict[str, Callable[[], SupportsInt]] = {
        "identity": lambda: session.product(v, u),
        "view": lambda: engine.product_view(p, q),
        "copy": lambda: engine.product(p, q),
        "output": lambda: z,
    }
    order = list(operations)
    if trial % 2:
        order.reverse()
    for name in order[trial % 4 :] + order[: trial % 4]:
        sample = timed(count, operations[name], expected)
        rows.append((*prefix, name, *sample, session.bytes_used))
    assert session.hits == count
    assert engine.stats()["root_hits"] == 2 * count
    return rows


def structured(
    family: str, i: int, trial: int, descriptors: DescriptorSession, session: HandleSession
) -> list[Row]:
    """Cross fixed and varying scalar workloads, with distinct canonical systems."""
    primes = (65537, 1000000007, 998244353, 2147483647)
    scalar = primes[i] if family == "vary-scalar" else primes[0]
    assert all(scalar % d for d in range(2, isqrt(scalar) + 1))
    forms = ((0, 1, 1, 0), (1, 0, 0, 1), (0, 1, 0, 0), (1, 1, 1, 0))
    d = forms[i if family == "vary-rules" else 0]
    rules = Morphism(2, {0: d[:2], 1: d[2:]})
    seed = (1,)
    depth = 16
    value = rules.evaluate(seed, depth).value
    expected = value * scalar
    start = now()
    token = descriptors.intern(rules, seed, depth, scalar)
    built = now()
    handle = descriptors.resolve(token)
    resolved = now()
    operand = session.from_descriptor(token)
    imported = now()
    output = int(operand)
    end = now()
    assert output == expected
    raw_session = Session()
    a, b = raw_session.pack(value), raw_session.pack(scalar)
    assert int(raw_session.product(a, b)) == expected
    first, second = session.intern(value), session.intern(scalar)
    assert int(session.product(first, second)) == expected
    prefix = (family, scalar, i, trial)
    cost = descriptors.bytes_used
    rows: list[Row] = [
        (*prefix, "intern", 1, built - start, 0, cost),
        (*prefix, "first", 1, resolved - built, 0, cost),
        (*prefix, "import", 1, imported - resolved, end - imported, session.bytes_used),
        (*prefix, "inclusive", 1, end - start, 0, session.bytes_used + cost),
    ]
    extra = session.intern(-31)
    assert int(session.product(operand, extra)) == -31 * expected
    operations: dict[str, Callable[[], SupportsInt]] = {
        "value-copy": lambda: raw_session.product(a, b),
        "value-view": lambda: raw_session.product_view(a, b),
        "identity": lambda: session.product(first, second),
        "resolve": lambda: descriptors.resolve(token),
        "import-hit": lambda: session.from_descriptor(token),
        "chain": lambda: session.product(operand, extra),
        "output": lambda: handle,
    }
    order = list(operations)
    if trial % 2:
        order.reverse()
    for name in order[trial % len(order) :] + order[: trial % len(order)]:
        sample = timed(32, operations[name], -31 * expected if name == "chain" else expected)
        rows.append((*prefix, name, *sample, cost + session.bytes_used))
    start = now()
    tokens = [descriptors.intern(rules, seed, depth, scalar) for _ in range(32)]
    elapsed = now() - start
    assert all(descriptors.resolve(t) is handle for t in tokens)
    rows.append((*prefix, "reintern", 32, elapsed, 0, cost))
    return rows


def main() -> None:
    """Write timings for independently primed contexts."""
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["case", "a", "b", "trial", "mode", "count", "ns", "output_ns", "bytes"])
    for trial in range(9):
        for a in (1, 2, 4, 8, 16, 32):
            for b in (a, 512, 2048):
                writer.writerows(raw(a, b, trial))
        for family in ("vary-rules", "vary-scalar"):
            descriptors = DescriptorSession(max_bytes=1 << 20, capacity=8)
            session = HandleSession(descriptors=descriptors)
            for i in range(4):
                writer.writerows(structured(family, i, trial, descriptors, session))


if __name__ == "__main__":
    main()
