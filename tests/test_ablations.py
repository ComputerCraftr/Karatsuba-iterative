"""Regression tests for the isolated dispatch and cache experiments."""

import pytest

from benchmarks.ablations import evaluate, gated, prepare, sliced, workloads
from karatsuba import MemoCache, PlannerCacheSynopsis


@pytest.mark.parametrize("bits", [2048, 4096])
def test_policy_results(bits: int) -> None:
    hints = PlannerCacheSynopsis((256, 512, 768, 1024))
    for _, x, y, blocks, names in workloads(bits, 71):
        for name in names:
            cache = prepare(name, 128, blocks)
            assert evaluate(name, x, y, cache, hints) == x * y
            if name == "no-write":
                assert cache.exec_probes > 1
                assert len(cache) == 0
            if name == "floor":
                assert all(
                    min(a.bit_length(), b.bit_length()) >= 256
                    for (a, b), _ in cache.entries_snapshot()
                )


def test_gate_reuses_exact_root_but_omits_children() -> None:
    x, y = (1 << 2047) + 45, (1 << 2046) + 65
    for native in (True, False):
        cache = MemoCache(128)
        assert gated(-x, y, cache, native=native) == -x * y
        assert len(cache) == 1
        assert gated(y, x, cache, native=native) == x * y
        assert cache.exec_hits == 1


def test_sliced_reuses_whole_chunk() -> None:
    for label, x, y, blocks, _ in workloads(8192, 71):
        if label.startswith("whole-"):
            cache = prepare("sliced", 128, blocks)
            entry = cache.peek(*blocks[0])
            assert entry is not None
            assert sliced(x, y, cache) == x * y
            assert entry.exec_hits == 1
            assert sliced(-y, x, cache) == -x * y


def test_root_only_bypass_loses_future_child_reuse() -> None:
    _, x, y, _, _ = workloads(4096, 71)[0]
    full = MemoCache(128)
    hints = PlannerCacheSynopsis(())
    assert evaluate("adaptive", x, y, full, hints) == x * y
    shift = ((4096 + 47) // 48) * 16
    mask = (1 << shift) - 1
    low = (abs(x) & mask, abs(y) & mask)
    assert full.peek(*low) is not None
    for mode in ("gate-fixed", "gate-native"):
        cache = MemoCache(128)
        assert evaluate(mode, x, y, cache, hints) == x * y
        assert cache.peek(*low) is None
