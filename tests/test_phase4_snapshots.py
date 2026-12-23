from dataclasses import asdict

import pytest

from benchmarks.phase4_snapshots import SnapshotReplayView, SnapshotWarmView
from karatsuba import MemoCache, adaptive_multiply_iterative, phase4_multiply_iterative
from karatsuba.block_convolution import BlockSpec
from karatsuba.phase4_planner import BlockConvolutionPlan


def test_snapshot_policies_and_isolation() -> None:
    cache = MemoCache(64, min_cache_bits=123)
    entry = cache.insert(11, 13, 143, 7)
    cache.get(13, 11, is_plan_probe=True)
    before = asdict(entry)
    for cls in (SnapshotWarmView, SnapshotReplayView):
        view = cls(cache)
        assert view.cutoff_bits == 64
        assert view.min_cache_bits == 123
        assert view.access_epoch == cache.access_epoch
        assert view.total_retained_bytes == cache.total_retained_bytes
        assert view.peek(-11, 13) is not entry
        assert asdict(view.peek(11, 13)) == before  # type: ignore[arg-type]
        assert view.get(-13, 11, is_plan_probe=True) is not None
        assert (view.plan_probes, view.plan_hits, view.exec_probes, view.exec_hits) == (1, 1, 0, 0)
        assert (view.get(-11, 13) is not None) == (cls is SnapshotWarmView)
        assert view.exec_probes == 1
        assert view.exec_hits == (cls is SnapshotWarmView)
        view.insert(3, 7, 21, 2)
        assert len(view) == 1
        assert view.peek(3, 7) is None
        assert asdict(entry) == before
    disabled = SnapshotReplayView(MemoCache(64, enabled=False, min_cache_bits=21))
    assert not disabled.enabled
    assert disabled.get(11, 13, is_plan_probe=True) is None
    assert disabled.get(11, 13) is None
    assert disabled.exec_probes == disabled.plan_probes == 0


@pytest.mark.parametrize("multiply", [adaptive_multiply_iterative, phase4_multiply_iterative])
def test_signed_exact_root_hit(multiply: object) -> None:
    cache = MemoCache(16, min_cache_bits=0)
    x, y = (1 << 300) + 123, (1 << 299) + 91
    cache.insert(x, y, x * y, 200)
    warm, replay = SnapshotWarmView(cache), SnapshotReplayView(cache)
    assert callable(multiply)
    assert multiply(-y, x, warm) == -x * y
    assert multiply(-y, x, replay) == -x * y
    assert warm.exec_hits == 1
    assert replay.exec_probes > 0
    assert replay.exec_hits == 0
    assert len(warm) == len(replay) == 1


def test_phase4_real_block_hit_and_replay() -> None:
    cache = MemoCache(16, min_cache_bits=0)
    low_x, low_y = 12345, 23111
    x, y = (54321 << 16) + low_x, (45678 << 16) + low_y
    cache.insert(low_x, low_y, low_x * low_y, 1)
    part = (BlockSpec(0, 1), BlockSpec(1, 1))
    plan = BlockConvolutionPlan(part, part, 0.0, 1)
    warm, replay = SnapshotWarmView(cache), SnapshotReplayView(cache)
    for view in (warm, replay):
        assert phase4_multiply_iterative(-x, y, view, forced_plan=plan) == -x * y
        assert view.get(low_x, low_y, is_plan_probe=True) is not None
        assert view.plan_hits == 1
        assert view.plan_probes == 1
        assert len(view) == 1
    assert warm.exec_hits >= 1
    assert replay.exec_hits == 0
    assert replay.exec_probes > 0


def test_adaptive_descendant_hit_and_planning_probe() -> None:
    cache = MemoCache(16, min_cache_bits=0)
    low_x, low_y = (1 << 63) + 11, (1 << 63) + 23
    x, y = ((1 << 63) + 3) << 64 | low_x, ((1 << 63) + 5) << 64 | low_y
    cache.insert(low_x, low_y, low_x * low_y, 4)
    warm, replay = SnapshotWarmView(cache), SnapshotReplayView(cache)
    for view in (warm, replay):
        assert adaptive_multiply_iterative(-x, y, view, toom3_min_bits=99999) == -x * y
        assert view.get(low_x, low_y, is_plan_probe=True) is not None
        assert (view.plan_probes, view.plan_hits) == (1, 1)
        assert len(view) == 1
    assert warm.exec_hits > 0
    assert replay.exec_probes > 0
    assert replay.exec_hits == 0
