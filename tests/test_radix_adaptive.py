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
