import json
import random
from copy import deepcopy
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from karatsuba import (
    BlockSpec,
    MemoCache,
    MemoEntry,
    Phase4MultiplicationStats,
    Phase4Planner,
    SubrangeIndex,
    adaptive_multiply_iterative,
    execute_block_convolution,
    phase4_multiply_iterative,
)
from karatsuba.runtime_cost_model import WIDTHS, RuntimeCostProfile

if TYPE_CHECKING:
    from pathlib import Path


def profile() -> RuntimeCostProfile:
    return RuntimeCostProfile(
        16, 32, tuple(tuple(x * y for x in WIDTHS) for y in WIDTHS), 10, 100, 1
    )


def test_profile_requires_matching_environment_and_dimensions(tmp_path: Path) -> None:
    path = tmp_path / "profile.json"
    model = profile()
    model.save(path)
    assert RuntimeCostProfile.load(path) == model
    data = json.loads(path.read_text())
    for i in range(len(data["environment"])):
        invalid = deepcopy(data)
        invalid["environment"][i] = "other"
        path.write_text(json.dumps(invalid))
        with pytest.raises(ValueError, match="incompatible"):
            RuntimeCostProfile.load(path)
    with pytest.raises(ValueError, match="dimensions"):
        replace(model, kernel=())
    with pytest.raises(ValueError, match="values"):
        replace(model, probe=-1)
    with pytest.raises(ValueError, match="cutoff"):
        replace(model, cutoff=16384)


@pytest.mark.parametrize("kind", [2, 3])
def test_repeated_children_and_admission(kind: int) -> None:
    model = profile()
    k = 512
    x = (1 << k) - 1
    y = x - 2
    a = sum(x << (j * k) for j in range(kind))
    b = sum(y << (j * k) for j in range(kind))
    threshold = 512 if kind == 3 else 4096
    cold = MemoCache(16)
    bypass = MemoCache(16, min_cache_bits=600)

    def cost(cache: MemoCache) -> int:
        return model.incumbent(a, b, cache, None, toom3_min_bits=threshold)

    assert cost(cold) < cost(bypass)
    before = cost(cold)
    cold.insert(x, y, x * y, 100)
    original = deepcopy(vars(cold))
    assert cost(cold) < before
    assert vars(cold) == original
    assert model.price(x, 0) == 0
    assert model.price(a, b) == model.price(b, a)


def test_duplicate_and_zero_cell_counts() -> None:
    cache = MemoCache()
    a, b = 65535, 65531
    cache.insert(a, b, a * b, 1)
    x, y = a + (a << 32), b + (b << 32)
    specs = tuple(BlockSpec(i, 1) for i in range(3))
    stats = Phase4MultiplicationStats()
    assert execute_block_convolution(-x, y, specs, specs, cache, stats) == -x * y
    assert (
        stats.total_matrix_cells,
        stats.unique_product_nodes,
        stats.externally_cached_product_nodes,
    ) == (9, 1, 1)
    cache.discard(x, y)
    plan = Phase4Planner().plan(x, y, cache)
    assert plan is not None
    assert plan.predicted_cached_products == 1


def test_gate_accepts_and_rejects_on_elapsed_time() -> None:
    rng = random.Random(42)
    a, b, c, d = [rng.getrandbits(512) | (1 << 511) for _ in range(4)]
    x, y = 3 + (a << 16) + (b << 528) + (1 << 1040), 7 + (c << 16) + (d << 528) + (1 << 1040)
    cache = MemoCache()
    for u in (a, b):
        for v in (c, d):
            cache.insert(u, v, u * v, 1)
    frozen = deepcopy(vars(cache))
    planner = Phase4Planner(profile=profile(), clock_ns=lambda: 0)
    result = planner.plan(x, y, cache)
    assert result is not None
    assert result.predicted_cached_products == 4
    assert vars(cache) == frozen
    clock = iter([0, 0, 10**9])
    late = Phase4Planner(profile=profile(), clock_ns=lambda: next(clock, 10**9))
    assert late.plan(x, y, cache) is None
    assert vars(cache) == frozen
    stats = Phase4MultiplicationStats()
    assert phase4_multiply_iterative(-x, y, cache, stats, planner=planner) == -x * y
    assert stats.block_searches == stats.block_convolution_nodes == 1
    assert stats.block_planner_ns > 0
    assert phase4_multiply_iterative(y, x, cache, stats, planner=late) == x * y
    assert stats.block_searches == 1


def test_budget_bypass_preserves_incumbent() -> None:
    class NoScan(MemoCache):
        def entries_snapshot(self) -> tuple[()]:
            raise AssertionError

    cache = NoScan()
    cache.insert(9, 13, 117, 1)
    other = deepcopy(cache)
    planner = Phase4Planner(profile=replace(profile(), scan=10**9))
    x, y = 2**1024 - 133, 2**1012 + 315
    assert phase4_multiply_iterative(x, -y, cache, planner=planner) == adaptive_multiply_iterative(
        x, -y, other
    )
    assert vars(cache) == vars(other)
    assert Phase4Planner(profile=replace(profile(), floor=0)).plan(x, y, cache) is None


def test_aligned_search_matches_mask_oracle() -> None:
    rng = random.Random(42)
    for width in (1, 2, 12, 127):
        mask = (1 << (16 * width)) - 1
        values = {rng.getrandbits(16 * width) | (1 << (16 * width - 1)), mask}
        cache = MemoCache()
        for value in values:
            cache.insert(value, value, value * value, 1)
        for x in ((1 << 8192) - 1, (1 << 8191) + (next(iter(values)) << 8) + (mask << 4096)):
            oracle = [
                (i, (x >> (16 * i)) & mask)
                for i in range(513 - width)
                if (x >> (16 * i)) & mask in values
            ]
            hits = SubrangeIndex(cache).discover_matches(-x, 5, 4)
            assert [(m.start_limb, m.value) for m in hits] == oracle[:4]


def test_safety_caps_precede_indexing_and_profile_fallback() -> None:
    class NoScan(MemoCache):
        def entries_snapshot(self) -> tuple[()]:
            raise AssertionError

    cache = NoScan()
    for i in range(4097):
        cache.insert(i + 1, i + 3, (i + 1) * (i + 3), 1)
    x = (1 << 8191) + 1
    assert Phase4Planner(profile=profile()).plan(x, x, cache) is None
    cache.reset_all()
    cache.insert(7, 11, 77, 1)
    for engine in ("recursive", "native32", "native64"):
        assert Phase4Planner(profile=replace(profile(), engine=engine)).plan(x, x, cache) is None
    assert Phase4Planner(profile=profile()).plan(1 << 16384, x, cache) is None
    with pytest.raises(ValueError, match="budget"):
        Phase4Planner(budget_fraction=float("nan"))


def test_circuit_bypass_retry_and_cache_epoch() -> None:
    from karatsuba.phase4_circuit import Phase4Circuit  # noqa: PLC0415

    cache = MemoCache()
    circuit = Phase4Circuit(profile(), misses=1, retry=2, capacity=1)
    for _ in range(4):
        assert circuit.plan(103, 99, cache) is None
    assert (circuit.attempts, circuit.bypasses) == (2, 2)
    cache.clear_entries()
    assert circuit.plan(103, 99, cache) is None
    assert circuit.attempts == 3
    assert circuit.plan(103, 99, MemoCache()) is None
    assert circuit.attempts == 4
    with pytest.raises(ValueError, match="positive"):
        Phase4Circuit(profile(), retry=0)


def test_matched_tree_and_exact_only_second_call() -> None:
    from benchmarks.cross_call import make_case  # noqa: PLC0415
    from benchmarks.matched_exact import Counts, multiply  # noqa: PLC0415
    from karatsuba import PlannerCacheSynopsis  # noqa: PLC0415

    case = make_case(4096, "low", 17001)
    for tree, expected in (("k2", 15), ("mixed", 25)):
        counts = Counts()
        cache = MemoCache(cutoff_bits=1024)
        public = MemoCache(cutoff_bits=1024)
        for idx, (x, y) in enumerate((case.first, case.second)):
            assert multiply(x, y, cache, tree=tree, reads=True, writes=True, counts=counts) == x * y
            assert (
                adaptive_multiply_iterative(
                    x,
                    y,
                    public,
                    synopsis=PlannerCacheSynopsis(()),
                    toom3_min_bits=512 if tree == "mixed" else 1000000,
                )
                == x * y
            )
            assert cache.entries_snapshot() == public.entries_snapshot()
            if idx == 0:
                assert counts.leaves == expected


def test_dense_postings_reject_before_cross_product() -> None:
    class CountingCache(MemoCache):
        checks = 0

        def peek(self, x: int, y: int) -> MemoEntry | None:
            self.checks += 1
            return super().peek(x, y)

    cache = CountingCache()
    for width in range(1, 10):
        value = (1 << (width * 16)) - 1
        cache.insert(value, value, value * value, 1)
    x = (1 << 4096) - 1
    assert Phase4Planner(profile=profile(), clock_ns=lambda: 0).plan(x, x, cache) is None
    assert cache.checks < 64
