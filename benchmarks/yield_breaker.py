# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Compare accepted partitions with observed execution reuse on immutable snapshots."""

import argparse
import csv
import sys
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter_ns
from typing import TYPE_CHECKING

from benchmarks.phase4_snapshots import SnapshotWarmView
from benchmarks.phase_reconciliation import fixture
from karatsuba import MemoCache, MemoEntry, Phase4Planner, phase4_multiply_iterative
from karatsuba.runtime_cost_model import RuntimeCostProfile

if TYPE_CHECKING:
    from karatsuba.phase4_planner import BlockConvolutionPlan
    from karatsuba.planner import PlannerCacheSynopsis


@dataclass
class Window:
    """One bounded size bucket for a single frozen workload epoch."""

    failures: int = 0
    remaining: int = 0

    def sample(self) -> bool:
        """Reserve a sample unless the current window is cooling down."""
        if self.remaining:
            self.remaining -= 1
            return False
        return True

    def observe(self, *, useful: bool) -> None:
        """Back off after two losses and resume after a successful retry."""
        self.failures = 0 if useful else self.failures + 1
        if self.failures >= 2:
            self.remaining = 4
            self.failures = 1


class ReadMeter(MemoCache):
    """Observe planner inspections and actual execution hits in either cache."""

    replay: bool
    peeks: int
    executed: list[MemoEntry]

    def peek(self, x: int, y: int) -> MemoEntry | None:
        """Count exact inspections, including the planner's unrecorded peeks."""
        self.peeks += 1
        return super().peek(x, y)

    def get(self, x: int, y: int, *, is_plan_probe: bool = False) -> MemoEntry | None:
        """Record executed entries while keeping planning probes neutral."""
        if self.replay and not is_plan_probe:
            self.exec_probes += 1
            self.access_epoch += 1
            return None
        entry = super().get(x, y, is_plan_probe=is_plan_probe)
        if entry is not None and not is_plan_probe:
            self.executed.append(entry)
        return entry


class Meter(ReadMeter, SnapshotWarmView):
    """Charge planning peeks separately from executed keys, with optional forced misses."""

    def __init__(self, source: MemoCache, *, replay: bool) -> None:
        """Create a read-only copy with independent counters."""
        super().__init__(source)
        self.replay = replay
        self.peeks = 0
        self.executed: list[MemoEntry] = []


class Trial(Phase4Planner):
    """Apply identical metering and retry limits to both benchmark arms."""

    def __init__(self, profile: RuntimeCostProfile, arm: str) -> None:
        """Start an isolated size bucket and a matched experimental search budget."""
        super().__init__(profile=profile, budget_fraction=0.2)
        self.arm = arm
        self.window = Window()
        self.spent = self.probes = self.sampled = self.accepted = 0

    def plan(
        self,
        x: int,
        y: int,
        cache: MemoCache,
        *,
        synopsis: PlannerCacheSynopsis | None = None,
        toom3_min_bits: int = 512,
    ) -> BlockConvolutionPlan | None:
        """Meter search peeks and elapsed planning time only during sampled requests."""
        assert isinstance(cache, ReadMeter)
        if self.arm == "off" or (self.arm != "always" and not self.window.sample()):
            return None
        self.sampled = 1
        before = cache.peeks
        start = perf_counter_ns()
        plan = super().plan(x, y, cache, synopsis=synopsis, toom3_min_bits=toom3_min_bits)
        self.spent = perf_counter_ns() - start
        self.probes = cache.peeks - before
        self.accepted = int(plan is not None)
        return plan

    def measure(self, pair: tuple[int, int], cache: ReadMeter) -> list[int]:
        """Run one signed call and charge only hits after an accepted search."""
        assert self.profile is not None
        self.spent = self.probes = self.sampled = self.accepted = 0
        cache.executed.clear()
        start = perf_counter_ns()
        result = phase4_multiply_iterative(*pair, cache, planner=self)
        credit = 0
        if self.sampled:
            if self.accepted:
                credit = sum(
                    self.profile.price_bits(e.operand_bits_x, e.operand_bits_y)
                    for e in cache.executed
                )
            # Planner time already contains peeks. Use a floor, never charge them twice.
            spend = max(self.spent, self.probes * self.profile.probe)
            useful = bool(self.accepted) if self.arm == "accept" else credit > spend
            self.window.observe(useful=useful)
        elapsed = perf_counter_ns() - start
        assert result == pair[0] * pair[1]
        return [
            elapsed,
            self.sampled,
            self.accepted,
            self.spent,
            self.probes,
            len(cache.executed),
            credit,
        ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("profiles", type=Path)
    profiles = parser.parse_args().profiles
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "case",
            "cutoff",
            "trial",
            "arm",
            "call",
            "ns",
            "sample",
            "accepted",
            "planner_ns",
            "peeks",
            "hits",
            "model_credit_ns",
        ]
    )
    for case, cutoff in (("small", 16), ("four", 128), ("central", 128)):
        profile = RuntimeCostProfile.load(profiles / f"iterative-{cutoff}.json")
        x, y, keys = fixture(case)
        source = MemoCache(cutoff_bits=cutoff)
        for a, b in keys:
            source.insert(a, b, a * b, 1)
        for replay in (False, True):
            for trial in range(6):
                arms = ["accept", "yield", "off"]
                arms = arms[trial % 3 :] + arms[: trial % 3]
                for arm in arms[::-1] if trial % 2 else arms:
                    cache = Meter(source, replay=replay)
                    planner = Trial(profile, arm)
                    for step in range(12):
                        pair = (-y, x) if step % 2 else (x, y)
                        row = planner.measure(pair, cache)
                        writer.writerow(
                            [
                                case + ("-replay" if replay else "-warm"),
                                cutoff,
                                trial,
                                arm,
                                step,
                                *row,
                            ]
                        )


if __name__ == "__main__":
    main()
