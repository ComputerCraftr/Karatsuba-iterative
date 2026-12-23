"""Check deterministic native wheel benchmark inputs and ordering."""

from benchmarks.native_wheel import operands, rotated


def test_operands_and_rotation() -> None:
    """Ratios and a full ordering cycle remain reproducible."""
    x, y = operands(1024, 42, 4)
    assert x < 0
    assert abs(x).bit_length() == 1024
    assert y.bit_length() == 256
    assert (x, y) == operands(1024, 42, 4)
    arms = ("a", "b", "c")
    assert len({rotated(arms, 42, trial, reverse=False)[0] for trial in range(3)}) == 3
    assert rotated(arms, 42, 0, reverse=True) == list(reversed(rotated(arms, 42, 0, reverse=False)))


def test_paired_fixture_shapes() -> None:
    """Cases have distinct signed roots and the expected size ratios."""
    from benchmarks.native_wheel import shared_cases  # noqa: PLC0415

    cases = shared_cases(42, bits=384)
    assert {row[0] for row in cases} >= {
        "low",
        "high",
        "midpoint",
        "interior",
        "no-share",
        "saturated",
        "frozen",
        "fixed-operand",
        "sparse",
        "repeating",
        "2to1",
        "4to1",
    }
    for label, first, second, _ in cases:
        assert first[0] < 0
        assert first[1] > 0
        assert second[0] > 0
        assert second[1] < 0
        assert sorted(map(abs, first)) != sorted(map(abs, second))
        if label in {"2to1", "4to1"}:
            ratio = 2 if label == "2to1" else 4
            assert abs(first[0]).bit_length() == ratio * first[1].bit_length()
        if label == "fixed-operand":
            assert second[0] == -first[0]


def test_session_pair_tracks_priming_and_freeze() -> None:
    """The two calls share one cache and freezing occurs between them."""
    from types import SimpleNamespace  # noqa: PLC0415

    from benchmarks.native_wheel import session_pair  # noqa: PLC0415

    class Session:
        def __init__(self, **_kwargs: object) -> None:
            self.calls = 0
            self.frozen = False

        def multiply(self, x: int, y: int) -> int:
            self.calls += 1
            return x * y

        def freeze(self) -> None:
            self.frozen = True

        def stats(self) -> dict[str, int]:
            return {"calls": self.calls, "frozen": int(self.frozen)}

    native = SimpleNamespace(Session=Session)

    record = session_pair(
        native,
        (-7, 9),
        (11, -7),
        width=64,
        floor=256,
        cutoff=1024,
        capacity=256,
        seed=3,
        saturated=False,
        opaque=False,
        frozen=True,
    )
    assert record["initial_stats"]["calls"] == 0
    assert record["calls"][0]["stats"] == {"calls": 1, "frozen": 0}
    assert record["calls"][1]["stats"] == {"calls": 2, "frozen": 1}
