import pytest

from karatsuba.provenance import Provenance


def test_shared_known_factors_and_cached_square() -> None:
    graph = Provenance(max_nodes=20, max_bytes=2048)
    p, q, r = (graph.atom(x) for x in (17, -19, 23))
    pq = graph.known_product(-323, (p, q))
    pr = graph.known_product(391, (p, r))
    expression = graph.multiply(pq, pr)
    assert graph.evaluate(expression) == (-323) * 391
    assert graph.squares == 1
    assert graph.evaluate(expression) == (-323) * 391
    assert graph.cache_hits > 0
    assert graph.squares == 1


def test_exact_division_and_supplied_identity() -> None:
    graph = Provenance()
    six, three, four, zero = (graph.atom(x) for x in (6, 3, 4, 0))
    assert graph.evaluate(graph.divide(six, three)) == 2
    with pytest.raises(ValueError, match="not exact"):
        graph.evaluate(graph.divide(six, four))
    with pytest.raises(ZeroDivisionError):
        graph.evaluate(graph.divide(six, zero))
    with pytest.raises(ValueError, match="do not match"):
        graph.known_product(11, (six, three))
    assert graph.evaluate(graph.known_product(1, ())) == 1


def test_nodes_are_immutable_owned_and_budgeted() -> None:
    graph = Provenance(max_nodes=2, max_bytes=16)
    node = graph.atom(7)
    assert graph.atom(7) is node
    other = Provenance().atom(7)
    with pytest.raises(ValueError, match="another graph"):
        graph.multiply(node, other)
    with pytest.raises(ValueError, match="nonnegative"):
        graph.power(node, -1)
    graph.power(node, 2)
    with pytest.raises(ValueError, match="budget"):
        graph.atom(13)
    with pytest.raises(ValueError, match="budget"):
        Provenance(max_bytes=1).atom(256)


def test_compact_dag_and_powers() -> None:
    graph = Provenance(max_nodes=150, max_bytes=1024)
    expression = graph.atom(-1)
    for _ in range(100):
        expression = graph.multiply(expression, expression)
    assert graph.evaluate(expression) == 1
    zero = graph.atom(0)
    assert graph.evaluate(graph.power(zero, 0)) == 1


def test_deep_shared_divisions_with_full_retained_budget() -> None:
    graph = Provenance(max_nodes=3000, max_bytes=1, max_result_bits=64)
    node = graph.atom(1)
    for _ in range(1200):
        node = graph.divide(graph.multiply(node, node), node)
    assert graph.evaluate(node) == 1
    assert graph.evaluate(node) == 1
    assert graph.cache_hits == 0


def test_power_guard_and_zero_exponent() -> None:
    graph = Provenance(max_nodes=50, max_bytes=64, max_result_bits=64)
    two, zero = graph.atom(2), graph.atom(0)
    assert graph.evaluate(graph.power(two, 63)) == 2**63
    with pytest.raises(ValueError, match="result bit budget"):
        graph.evaluate(graph.power(two, 10**50))
    invalid = graph.divide(two, zero)
    assert graph.evaluate(graph.power(invalid, 0)) == 1
    with pytest.raises(ZeroDivisionError):
        graph.evaluate(invalid)
    assert graph.evaluate(graph.power(zero, 0)) == 1
