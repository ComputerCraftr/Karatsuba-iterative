"""Correctness checks for the installed native extension and session API."""

from __future__ import annotations

import random

import pytest

from karatsuba import native

# An installed native wheel must expose the extension. A pure-Python checkout
# skips these tests, rather than accidentally testing its fallback as native.
pytest.importorskip("karatsuba._native")


@pytest.mark.parametrize("bits", [32, 64])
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


@pytest.mark.parametrize("bits", [32, 64])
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


def test_exact_budget_and_full_key_collisions() -> None:
    cache = native.Session(bits=32, capacity=5, max_bytes=24, hash_bits=0)
    for value in (7, 11, 13):
        assert cache.multiply(value, 3) == value * 3
    stats = cache.stats()
    assert stats["entries"] == 2
    assert stats["retained_bytes"] == 24
    assert stats["evictions"] == 1
    assert cache.multiply(-3, 11) == -33
    assert cache.stats()["prior_hits"] == 1
    cache.freeze()
    assert cache.multiply(7, 3) == 21
    assert cache.stats()["writes"] == 3
    assert cache.multiply(1 << 4000, 5) == 5 << 4000


@pytest.mark.parametrize("split", ["Fixed", "ExactOnly", "AdaptiveMask"])
def test_policies_and_shallow_admission(split: str) -> None:
    a, b = (1 << 4095) + 7, (1 << 4095) + 31
    for policy, count in (("ReadOnly", 0), ("DepthCapped", 1)):
        cache = native.Session(split=split, admission=policy, max_depth=0)
        assert cache.multiply(-a, b) == -a * b
        assert cache.stats()["entries"] == count
    cache = native.Session(split=split, admission="SecondMiss")
    for expected in (0, 1, 1):
        assert cache.multiply(13, -19) == -247
        assert cache.stats()["entries"] == expected
    cache = native.Session(split=split, min_admit_limbs=4096)
    assert cache.multiply(a, b) == a * b
    assert cache.stats()["entries"] == 1
    cache.clear()
    assert cache.stats()["retained_bytes"] == 0


@pytest.mark.parametrize("bits", [32, 64])
def test_non_aligned_child_only_hit(bits: int) -> None:
    # Root split 6144, upper child split 2048, actual retained width 2017.
    rng = random.Random(17001)

    def pair() -> tuple[int, int]:
        first = rng.getrandbits(18401) | (1 << 18400)
        top = rng.getrandbits(18401) | (1 << 18400)
        low = ((rng.getrandbits(3683) | (1 << 3682)) << 2017) | (first >> 16384)
        return first, ((top >> 6144) << 6144) | low

    a, c = pair()
    b, d = pair()
    # Probe the precise key in an independent replay, keeping the measured
    # two-call path free of any intervening reads or writes.
    replay = native.Session(bits=bits, floor=1024)
    assert replay.multiply(-a, b) == -a * b
    u, v = a >> 16384, b >> 16384
    assert replay.multiply(v, -u) == -u * v
    assert replay.stats()["root_hits"] == replay.stats()["prior_hits"] == 1
    for split in ("AdaptiveMask", "ExactOnly"):
        cache = native.Session(bits=bits, split=split, floor=1024)
        assert cache.multiply(-a, b) == -a * b
        assert cache.multiply(d, -c) == -c * d
        stats = cache.stats()
        assert stats["root_hits"] == 0
        assert stats["descendant_hits"] == int(split == "AdaptiveMask")
        if split == "AdaptiveMask":
            assert stats["last_hit_bits"] == 2017
            assert stats["shifted"] > 0


@pytest.mark.parametrize("algorithm", ["schoolbook", "karatsuba", "toom3", "toom4", "adaptive"])
def test_large_carry_chain(algorithm: str) -> None:
    x = (1 << 131073) - 1
    y = (1 << 131072) - 3
    for width in (32, 64):
        assert native.multiply(x, -y, bits=width, algorithm=algorithm) == -x * y
