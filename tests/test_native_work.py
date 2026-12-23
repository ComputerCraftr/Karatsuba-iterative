"""Exercise native work gating and immutable cached product views."""

import pytest

pytest.importorskip("karatsuba._native")
from karatsuba.native import Session


@pytest.mark.parametrize("bits", [32, 64])
def test_work_floor_and_scalar_hit(bits: int) -> None:
    s = Session(bits=bits, floor=0, cutoff=32, min_work=5, direct_limb=True)
    assert s.multiply(3, 4) == 12
    assert s.stats()["entries"] == 0
    x = (1 << (bits * 5)) + 7
    assert s.multiply(x, -9) == -9 * x
    assert s.multiply(-x, 9) == -9 * x
    assert s.stats()["root_hits"] >= 1


@pytest.mark.parametrize("bits", [32, 64])
def test_views_survive_eviction_clear_and_chain(bits: int) -> None:
    s = Session(bits=bits, floor=0, cutoff=32, capacity=1, max_bytes=4096, hash_bits=0)
    x, y = (1 << (bits * 4)) + 13, (1 << (bits * 4)) + 25
    a, b = s.pack(x), s.pack(-y)
    assert s.multiply(x, y) == x * y
    view = s.product_view(a, b)
    assert int(view) == -x * y
    assert view.limb_count() > 0
    assert view.storage_bytes() >= view.limb_count() * (s.stats()["limb_bits"] // 8)
    s.multiply(x + 2, y + 4)
    s.clear()
    assert s.stats()["pinned_bytes"] == view.storage_bytes()
    assert int(view) == -x * y
    assert int(s.product_view(view, a)) == -x * x * y
    s.freeze()
    assert int(s.product_view(view, b)) == x * y * y
    with pytest.raises(AttributeError, match="immutable"):
        view._value = 3  # noqa: SLF001
    with pytest.raises(ValueError, match="belong"):
        Session(bits=bits).product_view(view, a)


def test_import_limbs() -> None:
    s = Session(bits=32)
    digits = (999, 123, 55, 999)
    for base in (1000, 2**31):
        actual = s.from_limbs(digits, base, negative=True)
        assert int(actual) == -sum(d * base**i for i, d in enumerate(digits))
    with pytest.raises(ValueError, match="limb"):
        s.from_limbs((1000,), 1000)


@pytest.mark.parametrize("bits", [32, 64])
def test_pinned_pressure_and_root_policy(bits: int) -> None:
    import gc  # noqa: PLC0415

    s = Session(bits=bits, floor=0, cutoff=64, capacity=1, max_bytes=1024, hash_bits=0)
    x, y = (1 << 700) + 17, (1 << 700) + 33
    a, b = s.pack(x), s.pack(y)
    s.multiply(x, y)
    pinned = s.product_view(a, b)
    s.clear()
    held = s.stats()["pinned_bytes"]
    assert held == pinned.storage_bytes()
    assert held > 0
    for i in range(10):
        assert s.multiply(x + i + 1, y + 2 * i + 1) == (x + i + 1) * (y + 2 * i + 1)
        stats = s.stats()
        assert stats["pinned_bytes"] + stats["retained_bytes"] <= 1024
    del pinned
    gc.collect()
    assert s.stats()["pinned_bytes"] == 0
    gated = Session(bits=bits, min_admit_limbs=10, gate_root_limbs=True, direct_limb=True)
    assert gated.multiply(3, 7) == 21
    assert gated.stats()["entries"] == 0
    ordinary = Session(bits=bits, min_admit_limbs=10)
    assert ordinary.multiply(3, 7) == 21
    assert ordinary.multiply(3, 7) == 21
    assert ordinary.stats()["root_hits"] == 1


def test_prepared_owner_and_single_probe() -> None:
    session = Session()
    left, right = session.pack(-17), session.pack(31)
    assert int(session.product_view(left, right)) == -527
    assert session.stats()["probes"] == 1
    assert int(session.product(right, left)) == -527
    assert session.stats()["root_hits"] == 1
    with pytest.raises(ValueError, match="belong"):
        session.product(left, Session().pack(31))
