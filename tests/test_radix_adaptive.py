import random

import pytest

from karatsuba.radix import RadixSession, multiply_packed, pack, unpack


@pytest.mark.parametrize("base", [2, 3, 7, 10**9, 10**18, 10**39])
def test_distinct_roots_and_nonmidpoint(base: int) -> None:
    cache = RadixSession(base, cutoff=12)
    rng = random.Random(8012)
    # A 32-digit product is the low third of Call 1, then an off-center
    # endpoint in a 90-digit product.
    width = base**32
    a, b = (rng.randrange(width // base, width) for _ in range(2))
    for size in (96, 90):
        x, y = (
            rng.randrange(base ** (size - 33), base ** (size - 32)) * width + low for low in (a, b)
        )
        assert cache.multiply(-y, x) == -x * y
    assert cache.hits > 0
    assert cache.shifts > 0
    assert cache.toom_nodes > 0
    cache.clear()
    assert cache.hits == cache.shifts == cache.toom_nodes == 0


def test_packed_api() -> None:
    for mode in ("schoolbook", "karatsuba", "toom3", "adaptive"):
        a, b = 3**1000 + 5, 3**1024 - 1
        result = multiply_packed(pack(a, 3), pack(b, 3), radix=3, algorithm=mode)
        assert unpack(result, 3) == a * b


@pytest.mark.parametrize("base", [2, 3, 7, 10, 12, 10**9])
def test_packed_signed_context(base: int) -> None:
    from karatsuba.radix import PackedSession  # noqa: PLC0415

    session = PackedSession(base)
    x, y = (1 << 2000) - 1, (1 << 2400) + 15
    assert session.multiply(-x, y) == -x * y
    hits = session.stats()["hits"]
    assert session.multiply(y, x) == x * y
    assert session.stats()["hits"] == hits + 1
    assert PackedSession(base).stats()["hits"] == 0


def test_native_cached_upper_complement() -> None:
    ext = pytest.importorskip("karatsuba._radix")
    base = 10**9
    cache = ext.create_cache(base, 32, 128)
    high_x, high_y = (5, 6, 7, 8), (1, 2, 3, 4)
    ext.multiply(high_x, high_y, base, 8, "adaptive", 32, cache)
    x, y = (11,) * 6 + high_x, (13,) * 6 + high_y
    result = ext.multiply(y, x, base, 8, "adaptive", 32, cache)
    assert unpack(result, 10) == unpack(x, 10) * unpack(y, 10)
    assert ext.stats(cache)["prior_hits"] == 1
    assert ext.stats(cache)["shifted"] == 1


def test_early_toom_child_remains_discoverable() -> None:
    ext = pytest.importorskip("karatsuba._radix")
    base = 10**9
    cache = ext.create_cache(base, 32, 128)
    rng = random.Random(17001)
    x, y = (rng.randrange(base**35, base**36) for _ in range(2))
    a, b = (rng.randrange(base**17, base**18) * base**12 + v % base**12 for v in (x, y))
    ext.multiply(pack(x, 10), pack(y, 10), base, 12, "adaptive", 32, cache)
    assert ext.stats(cache)["entries"] > 8
    result = ext.multiply(pack(b, 10), pack(a, 10), base, 12, "adaptive", 32, cache)
    assert unpack(result, 10) == a * b
    assert ext.stats(cache)["prior_hits"] >= 1
    assert ext.stats(cache)["shifted"] >= 1
