import gc
import sys
from dataclasses import FrozenInstanceError

import pytest

from karatsuba.descriptors import DescriptorSession
from karatsuba.handles import HandleSession
from karatsuba.morphism import Morphism


def test_signed_chain_collision_and_owner() -> None:
    session = HandleSession()
    n = 1 << 65535
    a = session.intern(n)
    b = session.intern(n + sys.hash_info.modulus)
    assert a is not b
    assert a is session.intern(n)
    scalar = session.intern(-17)
    first = session.product(a, scalar)
    assert first is session.product(scalar, a)
    assert session.hits == 1
    result = session.product(first, b)
    assert int(result) == -17 * n * (n + sys.hash_info.modulus)
    with pytest.raises(FrozenInstanceError):
        setattr(result, "_serial", 0)  # noqa: B010
    with pytest.raises(ValueError, match="foreign"):
        session.product(a, HandleSession().intern(-17))


def test_pinned_budget_and_clear() -> None:
    session = HandleSession(capacity=1, max_bytes=1024)
    x, y = session.intern(2), session.intern(-3)
    z = session.product(x, y)
    before = session.bytes_used
    session.freeze()
    assert session.product(y, x) is z
    with pytest.raises(RuntimeError, match="frozen"):
        session.product(z, x)
    session.clear()
    assert session.bytes_used == before
    with pytest.raises(ValueError, match="cleared"):
        session.product(x, y)
    del x, y
    gc.collect()
    assert 0 < session.bytes_used < before
    del session
    assert int(z) == -6


def test_pins_limit_growth() -> None:
    s = HandleSession(capacity=1, max_bytes=512)
    pinned: list[object] = []
    with pytest.raises(MemoryError, match="budget"):
        pinned.extend(s.intern(i) for i in range(100))
    assert s.bytes_used <= 512
    pinned.clear()
    s.clear()
    gc.collect()
    assert s.bytes_used == 0


@pytest.mark.parametrize("base", [2, 3, 10, 12])
def test_descriptor_chain(base: int) -> None:
    descriptor = DescriptorSession(max_bytes=65536, capacity=2)
    system = Morphism(base, {1: (1, 0), 0: (0, 1)})
    token = descriptor.intern(system, (1,), 12, -19)
    session = HandleSession(descriptors=descriptor)
    operand = session.from_descriptor(token)
    assert operand is session.from_descriptor(token)
    result = session.product(operand, session.intern(23))
    assert int(result) == system.evaluate((1,), 12).value * -19 * 23
    other = DescriptorSession(max_bytes=65536, capacity=2)
    with pytest.raises(ValueError, match="session"):
        HandleSession(descriptors=other).from_descriptor(token)
