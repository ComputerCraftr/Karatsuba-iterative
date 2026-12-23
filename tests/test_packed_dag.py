import pytest

from karatsuba.morphism import Morphism
from karatsuba.packed_dag import evaluate


@pytest.mark.parametrize("base", [2, 3, 7, 10, 12, 2**32 - 1, 10**40])
@pytest.mark.parametrize("scalar", [-((1 << 193) - 1), 0, 33])
def test_layers(base: int, scalar: int) -> None:
    rules = {0: (0, 1), 1: (2, 0), 2: ()}
    coding = {0: 0, 1: base - 1, 2: 1}
    morphism = Morphism(base, rules, coding=coding)
    seed = (0, 2, 1)
    word: tuple[int, ...] = seed
    for depth in range(11):
        expected = 0
        for symbol in word:
            expected = expected * base + coding[symbol]
        actual = evaluate(morphism, seed, depth, scalar)
        assert actual == evaluate(morphism, seed, depth, scalar, native=False)
        assert int(actual) == expected * scalar
        assert actual.length == len(word)
        word = tuple(c for s in word for c in rules[s])


def test_missing_and_empty() -> None:
    m = Morphism(2, {0: (0, 0), 1: ()})
    assert evaluate(m, (), 200, 4).length == 0
    assert evaluate(m, (0, 1), 21, -67).length == 1 << 21
    with pytest.raises(ValueError, match="digit"):
        evaluate(m, (2,), 1, 45)


def test_deep_modular_and_nonuniform() -> None:
    # A uniform repunit admits a closed modular oracle at enormous depth.
    m = Morphism(2, {1: (1, 1)})
    result = m.multiply_scalar((1,), 2048, -9, modulus=72)
    assert result.length == 1 << 2048
    assert result.value == -9 * (pow(2, result.length, 72) - 1) % 72
    for rules in ({0: (0, 1), 1: (2,), 2: (0,)}, {0: (0, 0, 1), 1: (0,)}):
        word: tuple[int, ...] = (1, 0)
        system = Morphism(3, rules)
        for depth in range(7):
            expected = 0
            for digit in word:
                expected = expected * 3 + digit
            assert int(evaluate(system, (1, 0), depth, -31)) == -31 * expected
            word = tuple(c for s in word for c in rules[s])
