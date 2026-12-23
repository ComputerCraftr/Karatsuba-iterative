"""Exercise bounded exploratory lookahead without timing assertions."""

import random
from importlib import import_module
from unittest.mock import patch

from benchmarks.lookahead import Lookahead, _children
from karatsuba import MemoCache, PlannerCacheSynopsis, adaptive_multiply_recursive
from karatsuba.splits import choose_split


def test_candidate_children_reconstruct_products() -> None:
    """Compare each Karatsuba and Toom evaluation against independent arithmetic."""
    rng = random.Random(987)
    for _ in range(20):
        x, y = rng.getrandbits(192), rng.getrandbits(192)
        for kind, shift in ((2, 96), (3, 64)):
            children = _children(x, y, kind, shift)
            products = [a * b for a, b in children]
            base = 1 << shift
            if kind == 2:
                low, total, high = products
                assert high * base**2 + (total - high - low) * base + low == x * y
            else:
                a = (x & (base - 1)) - ((x >> shift) & (base - 1)) + (x >> (2 * shift))
                b = (y & (base - 1)) - ((y >> shift) & (base - 1)) + (y >> (2 * shift))
                p0, p1, pn, p2, p4 = products
                if (a < 0) != (b < 0):
                    pn = -pn
                c2 = (p1 + pn) // 2 - p0 - p4
                temp = (p1 - pn) // 2
                c3 = ((p2 - p0 - 16 * p4) // 2 - 2 * c2 - temp) // 3
                c1 = temp - c3
                assert p0 + c1 * base + c2 * base**2 + c3 * base**3 + p4 * base**4 == x * y


def test_budget_reset_and_recursive_product() -> None:
    rng = random.Random(194)
    x, y = rng.getrandbits(1536), rng.getrandbits(1536)
    cache = MemoCache(cutoff_bits=128)
    selector = Lookahead(max_nodes=2, min_bits=1024)
    selector.begin(cache)
    with patch.object(import_module("karatsuba.adaptive_recursive"), "choose_split", selector):
        assert adaptive_multiply_recursive(x, -y, cache) == -(x * y)
    assert selector.nodes <= 2
    cache.clear_entries()
    selector.begin(cache)
    assert selector.nodes == selector.refreshes == selector.replan_ns == 0
    with patch.object(import_module("karatsuba.adaptive_recursive"), "choose_split", selector):
        assert adaptive_multiply_recursive(y, x, cache) == x * y
    assert selector.nodes <= 2


def test_zero_budget_preserves_standard_planner() -> None:
    x, y = (1 << 1535) + 123, (1 << 1534) + 456
    cache = MemoCache()
    hints = PlannerCacheSynopsis((512, 768, 1024))
    selector = Lookahead(max_nodes=0)
    selector.begin(cache)
    assert selector(x, y, cache, hints, 512) == choose_split(x, y, cache, hints, 512)
    assert selector.nodes == 0


def test_selected_split_against_small_frozen_oracle() -> None:
    """Report a valid achievable cost without claiming heuristic optimality."""
    from tests.test_historical_splits import _exhaustive_frozen_cost  # noqa: PLC0415

    x = (1 << 63) + (17 << 32) + 123
    y = (1 << 62) + (29 << 32) + 321
    cache = MemoCache(min_cache_bits=0)
    cache.insert(123, 321, 123 * 321, 1)
    hints = PlannerCacheSynopsis((16, 32, 48))
    selector = Lookahead(max_nodes=1, min_bits=16)
    selector.begin(cache)
    kind, shift = selector(x, y, cache, hints, 1024)
    assert kind == 2
    snapshot = frozenset({(123, 321)})
    selected = sum(_exhaustive_frozen_cost(a, b, snapshot) for a, b in _children(x, y, kind, shift))
    optimum = _exhaustive_frozen_cost(x, y, snapshot)
    assert selected == optimum == 6
