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


@pytest.mark.parametrize("radix", [2, 3, 7, 10, 12, 10**9])
@pytest.mark.parametrize("algorithm", ["schoolbook", "karatsuba", "toom3"])
def test_native_packed(radix: int, algorithm: str) -> None:
    pytest.importorskip("karatsuba._radix")
    from karatsuba.radix import multiply_packed  # noqa: PLC0415

    rng = random.Random(49)
    for _ in range(30):
        left, right = rng.getrandbits(400), rng.getrandbits(390)
        result = multiply_packed(
            pack(left, radix), pack(right, radix), radix=radix, algorithm=algorithm
        )
        assert unpack(result, radix) == left * right


@pytest.mark.parametrize("radix", [2, 3, 7, 10, 12, 10**9, 10**18])
@pytest.mark.parametrize("algorithm", ["schoolbook", "karatsuba", "toom3"])
def test_native_packed_64(radix: int, algorithm: str) -> None:
    pytest.importorskip("karatsuba._radix")
    from karatsuba.radix import multiply_packed  # noqa: PLC0415

    rng = random.Random(92)
    for _ in range(15):
        left, right = rng.getrandbits(700), rng.getrandbits(680)
        try:
            result = multiply_packed(
                pack(left, radix, 64),
                pack(right, radix, 64),
                radix=radix,
                algorithm=algorithm,
                bits=64,
            )
        except ValueError as exc:
            if "require 128-bit" in str(exc):
                pytest.skip("compiler has no 128-bit integer support")
            raise
        assert unpack(result, radix, 64) == left * right


@pytest.mark.parametrize("bits", [32, 64])
@pytest.mark.parametrize("algorithm", ["schoolbook", "karatsuba", "toom3"])
def test_native_full_carry_chains(bits: int, algorithm: str) -> None:
    native = pytest.importorskip("karatsuba._radix")
    base = (1 << bits) - 1
    limbs = (base - 1,) * 15
    try:
        result = native.multiply(limbs, limbs, base, 2, algorithm, bits)
    except ValueError as exc:
        if bits == 64 and "require 128-bit" in str(exc):
            pytest.skip("compiler has no 128-bit integer support")
        raise
    value = sum(limb * base**i for i, limb in enumerate(limbs))
    assert sum(limb * base**i for i, limb in enumerate(result)) == value * value


@pytest.mark.parametrize("bits", [32, 64])
def test_native_adaptive_opaque_cache(bits: int) -> None:
    native = pytest.importorskip("karatsuba._radix")
    radix = 7
    base, _ = pack_parameters(radix, bits)
    try:
        cache = native.create_cache(base, bits, 8)
    except ValueError as exc:
        if bits == 64 and "require 128-bit" in str(exc):
            pytest.skip("compiler has no 128-bit integer support")
        raise
    rng = random.Random(881)
    for _ in range(40):
        left, right = rng.getrandbits(550), rng.getrandbits(510)
        a, b = pack(left, radix, bits), pack(right, radix, bits)
        for x, y in ((a, b), (b, a)):
            result = native.multiply(x, y, base, 2, "adaptive", bits, cache)
            assert unpack(result, radix, bits) == left * right
    with pytest.raises(ValueError, match="context mismatch"):
        native.multiply((1,), (2,), base - 1, 2, "adaptive", bits, cache)
    with pytest.raises(ValueError, match="invalid radix cache"):
        native.create_cache(base, bits, -1)
    with pytest.raises(ValueError, match="PyCapsule"):
        native.multiply((1,), (2,), base, 2, "adaptive", bits, {})


def test_native_adaptive_prior_hits_and_shift() -> None:
    native = pytest.importorskip("karatsuba._radix")
    base = 10**9
    cache = native.create_cache(base, 32, 128)
    low_x, low_y = (101, 202, 303, 404), (505, 606, 707, 808)
    native.multiply(low_x, low_y, base, 2, "adaptive", 32, cache)
    x = (*low_x, 71, 72, 73, 74, 75, 76)
    y = (*low_y, 81, 82, 83, 84, 85, 86)
    actual = native.multiply(x, y, base, 2, "adaptive", 32, cache)
    assert sum(v * base**i for i, v in enumerate(actual)) == (
        sum(v * base**i for i, v in enumerate(x)) * sum(v * base**i for i, v in enumerate(y))
    )
    stats = native.stats(cache)
    assert stats["calls"] == 2
    assert stats["prior_hits"] >= 1
    assert stats["shifted"] >= 1
    assert stats["karatsuba"] + stats["toom3"] > 0
