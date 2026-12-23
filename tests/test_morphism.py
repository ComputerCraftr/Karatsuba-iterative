"""Check substitution DAGs against bounded literal expansions."""

# ruff: noqa: PT011, D102, D107

import pytest

from karatsuba.morphism import BlockMultiplier, Morphism


def literal(
    word: tuple[int, ...], rules: dict[int, tuple[int, ...]], depth: int
) -> tuple[int, ...]:
    """Expand only small test examples as an independent oracle."""
    for _ in range(depth):
        word = tuple(child for symbol in word for child in rules.get(symbol, (symbol,)))
    return word


@pytest.mark.parametrize(
    "rules",
    [
        {0: (0, 1), 1: (1, 0)},
        {0: (0, 1), 1: (0,)},
        {0: (0, 1), 1: (2, 3), 2: (0, 3), 3: (2, 1)},
        {0: (), 1: (1, 0, 2), 2: (2, 1)},
    ],
)
@pytest.mark.parametrize("depth", range(6))
def test_substitutions(rules: dict[int, tuple[int, ...]], depth: int) -> None:
    """Uniform and nonuniform rules agree with literal expansion in base five."""
    morphism = Morphism(5, rules)
    word = (0, 1, 2)
    expanded = literal(word, rules, depth)
    value = 0
    for digit in expanded:
        value = value * 5 + digit
    summary = morphism.evaluate(word, depth)
    assert summary.length == len(expanded)
    assert summary.value == value
    for scalar in (-17, 0, 23):
        for limb_digits in (1, 2, 4):
            exact = morphism.multiply_scalar(word, depth, scalar, limb_digits=limb_digits)
            modular = morphism.multiply_scalar(
                word, depth, scalar, modulus=97, limb_digits=limb_digits
            )
            assert exact.value == scalar * value
            assert exact.length == len(expanded)
            assert modular.value == scalar * value % 97
            assert modular.length == len(expanded)
    assert morphism.evaluate(word, depth, modulus=97).value == value % 97


def test_invalid_and_empty() -> None:
    """Invalid bases, symbols, depths and moduli fail before evaluation."""
    with pytest.raises(ValueError):
        Morphism(1, {})
    with pytest.raises(ValueError):
        Morphism(3, {0: (3,)})
    morphism = Morphism(3, {0: ()})
    assert morphism.multiply_scalar((0,), 1, -5).length == 0
    with pytest.raises(ValueError):
        morphism.evaluate((3,), 1)
    with pytest.raises(ValueError):
        morphism.evaluate((0,), -1)
    with pytest.raises(ValueError):
        morphism.multiply_scalar((0,), 1, 3, modulus=0)


class Session:
    """Minimal exact packed session with an observable product count."""

    def __init__(self) -> None:
        self.calls = 0

    def pack(self, value: int) -> object:
        return value

    def product(self, x: object, y: object) -> object:
        self.calls += 1
        return int(x) * int(y)  # type: ignore[call-overload]


def test_repeated_blocks_are_bound_to_scalar_and_radix() -> None:
    """Repeated blocks reuse products only inside their own context."""
    session = Session()
    first = BlockMultiplier(-7, 10, 2, session)
    assert first.multiply(121212) == -7 * 121212
    assert session.calls == 1
    assert first.multiply(-1212) == 7 * 1212
    assert session.calls == 1
    second = BlockMultiplier(9, 10, 2, session)
    assert second.multiply(1212) == 9 * 1212
    assert session.calls == 2


def test_nonbinary_symbol_coding() -> None:
    """Four Rudin-Shapiro symbols can map to binary output digits."""
    rules: dict[int, tuple[int, ...]] = {10: (10, 11), 11: (10, 12), 12: (13, 11), 13: (13, 12)}
    coding = {10: 0, 11: 0, 12: 1, 13: 1}
    morphism = Morphism(2, rules, coding=coding)
    expanded = literal((10, 13), rules, 5)
    expected = 0
    for symbol in expanded:
        expected = expected * 2 + coding[symbol]
    assert morphism.multiply_scalar((10, 13), 5, -7).value == -7 * expected
    assert morphism.evaluate((10, 13), 5).value == expected
    with pytest.raises(ValueError):
        Morphism(2, {10: (11,)}, coding={10: 0})
