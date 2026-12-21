"""Check the behavior of the additional benchmark fixtures."""

import pytest

import karatsuba.adaptive_multiply as engine
from benchmarks.cache_pressure import CAPACITY, WIDTHS, pressure, trap
from benchmarks.live_widths import Indexed
from benchmarks.split_costs import cold, worked
from karatsuba.splits import choose_split


def test_production_and_fifo_have_different_capacity_semantics() -> None:
    prod = pressure(71, "default", CAPACITY)
    fifo = pressure(71, "fifo", CAPACITY)
    assert prod["widths_before"] == fifo["widths_before"] == len(WIDTHS)
    writes = prod["execution_probes"]
    assert isinstance(writes, int)
    assert 0 < writes < 331
    assert prod["final"] == CAPACITY + writes
    assert prod["evictions"] == 0
    assert fifo["final"] == CAPACITY
    assert fifo["evictions"] == fifo["execution_probes"] == writes


@pytest.mark.parametrize(("bits", "shift"), [(2048, 688), (3072, 512), (4096, 512)])
def test_asymmetric_cached_thirds(bits: int, shift: int) -> None:
    result = trap(bits, 1024, 71)
    assert result["root"] == (2, shift)
    assert result["lure_exec_hits"] == int(bits == 2048)


def test_experimental_choices_do_not_change_the_engine() -> None:
    worked(71, 128)
    cold(42, 1024, mixed=False)
    assert vars(engine)["choose_split"] is choose_split


def test_live_width_counts_survive_duplicate_and_swapped_eviction() -> None:
    cache = Indexed()
    a, b, c = (1 << 127) + 3, (1 << 255) + 7, (1 << 127) + 5
    for x, y in [(a, b), (b, a), (b, c)]:
        cache.insert(x, y, x * y, 1)
    assert cache.live == (1 << 8) | (1 << 16)
    cache.discard(-b, a)
    assert cache.live == (1 << 8) | (1 << 16)
    cache.discard(c, b)
    assert cache.live == 0
    cache.insert(a, a, a * a, 1)
    cache.reset_all()
    assert not cache.live
