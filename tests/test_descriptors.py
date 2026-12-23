"""Check descriptor ownership, laziness, immutability and retained budgets."""

import gc

import pytest

from karatsuba.descriptors import DescriptorSession
from karatsuba.morphism import Morphism


def test_intern_resolve_and_source_mutation() -> None:
    """Equal reachable tables share a handle and ignore later source changes."""
    rules = {0: [0, 1], 1: [1, 0], 7: [7]}
    coding = {0: 0, 1: 1, 7: 1}
    morphism = Morphism(2, rules, coding=coding)
    session = DescriptorSession(max_bytes=10000, capacity=2)
    token = session.intern(morphism, [0, 1], 4, -9)
    assert session.hits == 0
    other = Morphism(2, {0: (0, 1), 1: (1, 0)}, coding={0: 0, 1: 1})
    token2 = session.intern(other, [0, 1], 4, -9)
    assert session.hits == 1
    assert session.resolve(token) is session.resolve(token2)
    expected = other.multiply_scalar([0, 1], 4, -9).value
    rules[0].append(1)
    morphism.rules[0] = (1,)
    assert int(session.resolve(token)) == expected
    assert int(session.resolve(token).packed) == expected


def test_clear_freeze_eviction_and_owner() -> None:
    """Tokens invalidate on clear while resolved views survive every cache transition."""
    morphism = Morphism(2, {0: (0, 1), 1: (1, 0)})
    session = DescriptorSession(max_bytes=10000, capacity=1)
    token = session.intern(morphism, [1], 5, 3)
    handle = session.resolve(token)
    expected = int(handle)
    retained = session.bytes_used
    session.intern(morphism, [0], 5, 7)
    assert int(handle) == expected
    assert session.bytes_used >= retained
    with pytest.raises(ValueError, match="another session"):
        DescriptorSession(max_bytes=10000, capacity=1).resolve(token)
    session.freeze()
    with pytest.raises(RuntimeError, match="frozen"):
        session.intern(morphism, [1], 9, 99)
    session.clear()
    with pytest.raises(ValueError, match="another session"):
        session.resolve(token)
    del session, token
    gc.collect()
    assert int(handle) == expected


def test_pinned_bytes_cannot_be_reused() -> None:
    """Eviction and clear retain charges until the last token and handle disappear."""
    morphism = Morphism(2, {0: (0, 1), 1: (1, 0)})
    probe = DescriptorSession(max_bytes=10000, capacity=1)
    token = probe.intern(morphism, [0], 4, 5)
    handle = probe.resolve(token)
    required = probe.bytes_used
    session = DescriptorSession(max_bytes=required, capacity=1)
    pinned = session.intern(morphism, [0], 4, 5)
    view = session.resolve(pinned)
    session.clear()
    assert session.bytes_used == required
    with pytest.raises(MemoryError, match="budget"):
        session.intern(morphism, [1], 4, 7)
    del pinned, view
    gc.collect()
    assert session.bytes_used == 0
    del token, handle


def test_packed_result_keeps_its_charge() -> None:
    """External packed views stay charged even after token and handle release."""
    morphism = Morphism(2, {0: (0, 1), 1: (1, 0)})
    session = DescriptorSession(max_bytes=10000, capacity=1)
    token = session.intern(morphism, [1], 6, 17)
    handle = session.resolve(token)
    packed = handle.packed
    before = session.bytes_used
    session.clear()
    del token, handle
    gc.collect()
    assert 0 < session.bytes_used < before
    assert int(packed) == morphism.multiply_scalar([1], 6, 17).value
    del packed
    gc.collect()
    assert session.bytes_used == 0


def test_session_and_handles_are_collectable() -> None:
    """Finalizer bookkeeping does not keep a discarded session alive."""
    import weakref  # noqa: PLC0415

    session = DescriptorSession(max_bytes=10000, capacity=1)
    morphism = Morphism(2, {0: (0, 1), 1: (1, 0)})
    token = session.intern(morphism, [0], 5, 3)
    session.resolve(token)
    owner_ref = weakref.ref(session)
    del session, token
    gc.collect()
    assert owner_ref() is None


def test_materialization_rejects_over_budget_and_keys_remain_exact() -> None:
    """A lazy result cannot exceed the cap and full scalar differences matter."""
    morphism = Morphism(2, {0: (0, 1), 1: (1, 0)})
    initial = DescriptorSession(max_bytes=10000, capacity=4)
    token = initial.intern(morphism, [1], 12, 5)
    plan_size = initial.bytes_used
    constrained = DescriptorSession(max_bytes=plan_size, capacity=1)
    constrained_token = constrained.intern(morphism, [1], 12, 5)
    with pytest.raises(MemoryError, match="budget"):
        constrained.resolve(constrained_token)
    assert constrained.bytes_used <= constrained.max_bytes
    other = initial.intern(morphism, [1], 12, 5 + (1 << 64))
    assert int(initial.resolve(other)) != int(initial.resolve(token))
    assert initial.hits == 0


def test_copied_tokens_cannot_forge_authentication() -> None:
    """Copied fields cannot authenticate a different or fabricated handle."""
    from dataclasses import replace  # noqa: PLC0415

    morphism = Morphism(2, {0: (0, 1), 1: (1, 0)})
    first = DescriptorSession(max_bytes=10000, capacity=2)
    second = DescriptorSession(max_bytes=10000, capacity=2)
    one = first.intern(morphism, [0], 4, 5)
    two = second.intern(morphism, [1], 4, 7)
    with pytest.raises(ValueError, match="another session"):
        first.resolve(replace(one, _handle=two._handle))  # noqa: SLF001
    with pytest.raises(ValueError, match="another session"):
        first.resolve(replace(two, _owner=one._owner, _generation=one._generation))  # noqa: SLF001
    with pytest.raises(ValueError, match="another session"):
        first.resolve(replace(one))


def test_view_does_not_pin_session_or_other_entries() -> None:
    """A live result does not keep its owner and unrelated cached handles alive."""
    import weakref  # noqa: PLC0415

    morphism = Morphism(2, {0: (0, 1), 1: (1, 0)})
    session = DescriptorSession(max_bytes=10000, capacity=2)
    token = session.intern(morphism, [0], 5, 3)
    view = session.resolve(token)
    session.intern(morphism, [1], 5, 7)
    owner = weakref.ref(session)
    del session, token
    gc.collect()
    assert owner() is None
    assert int(view) == morphism.multiply_scalar([0], 5, 3).value


def test_registered_token_field_tampering_is_rejected() -> None:
    """Identity registration also binds the actual originally minted handle."""
    morphism = Morphism(2, {0: (0, 1), 1: (1, 0)})
    first = DescriptorSession(max_bytes=10000, capacity=1)
    second = DescriptorSession(max_bytes=10000, capacity=1)
    one = first.intern(morphism, [0], 4, 5)
    two = second.intern(morphism, [1], 4, 7)
    object.__setattr__(one, "_handle", two._handle)  # noqa: SLF001
    with pytest.raises(ValueError, match="another session"):
        first.resolve(one)
