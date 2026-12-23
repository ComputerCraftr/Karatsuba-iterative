"""Correctness checks for the installed native extension and session API."""

from __future__ import annotations

import random

import pytest

from karatsuba import native

# An installed native wheel must expose the extension. A pure-Python checkout
# skips these tests, rather than accidentally testing its fallback as native.
pytest.importorskip("karatsuba._native")


@pytest.mark.parametrize("bits", [8, 16, 32, 64])
@pytest.mark.parametrize("algorithm", ["schoolbook", "karatsuba", "toom3", "toom4", "adaptive"])
def test_signs_zero_boundaries_and_carries(bits: int, algorithm: str) -> None:
    """Check carry propagation, signed values and uneven operand sizes."""
    for length in (1, bits - 1, bits, bits + 1, bits * 2, bits * 5 + 1, 1024, 4097):
        full = (1 << length) - 1
        cases = (
            (full, full),
            (full, full - 1),
            (1 << length, full),
            (0, full),
            (-full, full),
            (-full, -full),
            (full, 1),
        )
        for left, right in cases:
            assert (
                native.multiply(left, right, bits=bits, algorithm=algorithm, cutoff=32)
                == left * right
            )


@pytest.mark.parametrize("bits", [8, 16, 32, 64])
def test_collisions_eviction_and_prepared_products(bits: int) -> None:
    """Repeated colliding keys cannot return another pair's product."""
    rng = random.Random(9824 + bits)
    session = native.Session(bits=bits, capacity=2, floor=0, cutoff=32, hash_bits=0)
    pairs = [(rng.getrandbits(384), rng.getrandbits(257)) for _ in range(12)]
    for left, right in [*pairs, *reversed(pairs), *pairs]:
        assert session.multiply(left, right) == left * right
        assert session.multiply(-right, left) == -left * right
        assert int(session.product(session.pack(left), session.pack(-right))) == -left * right
    session.clear()
    for left, right in pairs:
        assert session.multiply(left, right) == left * right


def test_disabled_and_independent_sessions() -> None:
    """Disabled storage and independent opaque sessions produce exact results."""
    left, right = (1 << 800) - 1, (1 << 701) + 9
    empty = native.Session(capacity=0, floor=0, cutoff=32, hash_bits=0)
    first = native.Session(capacity=1, floor=0, cutoff=32, hash_bits=0)
    second = native.Session(capacity=1, floor=0, cutoff=32, hash_bits=0)
    for session in (empty, first, second):
        assert session.multiply(left, right) == left * right
        assert session.multiply(left, right) == left * right
    first.clear()
    assert second.multiply(left, right) == left * right
    assert first.multiply(left, right) == left * right
