"""Check runtime radix conversion and multiplication."""

import random

import pytest

from karatsuba.radix import RadixSession, pack, pack_parameters, unpack


@pytest.mark.parametrize("radix", [2, 3, 7, 10, 12, 10**9, 10**18, 2**80])
@pytest.mark.parametrize("algorithm", ["schoolbook", "karatsuba", "toom3", "adaptive"])
def test_signed_products(radix: int, algorithm: str) -> None:
    rng = random.Random(23)
    session = RadixSession(radix, cutoff=2, capacity=3)
    for _ in range(12):
        x, y = rng.getrandbits(170), rng.getrandbits(161)
        for left, right in ((x, y), (-x, y), (x, -y), (0, y)):
            assert session.multiply(left, right, algorithm=algorithm) == left * right


@pytest.mark.parametrize("radix", [2, 3, 7, 10, 12, 10**9, 10**18])
def test_pack_roundtrip(radix: int) -> None:
    base, power = pack_parameters(radix, 64)
    assert base == radix**power
    assert base <= (1 << 64) - 1 < base * radix
    value = (1 << 500) - 1
    assert unpack(pack(value, radix, 64), radix, 64) == value
