"""Separate arithmetic replay, actual root planning and repeated discovery failures."""

import argparse
import csv
import sys
from pathlib import Path
from time import perf_counter_ns

from benchmarks.phase4_snapshots import SnapshotReplayView, SnapshotWarmView
from benchmarks.phase_reconciliation import fixture
from karatsuba import (
    MemoCache,
    Phase4Planner,
    PlannerCacheSynopsis,
    karatsuba_cold_work,
    phase4_multiply_iterative,
)
from karatsuba.phase4_circuit import Phase4Circuit
from karatsuba.runtime_cost_model import RuntimeCostProfile


def controls(profiles: Path) -> None:
    """Hold the arithmetic partition fixed across independent read-only views."""
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["case", "cutoff", "trial", "arm", "ns", "exec_hits", "attempts", "bypasses"])
    for name in ("four", "central"):
        x, y, keys = fixture(name)
        for cutoff in (16, 128, 1024):
            profile = RuntimeCostProfile.load(profiles / f"iterative-{cutoff}.json")
            source = MemoCache(cutoff_bits=cutoff)
            for a, b in keys:
                source.insert(a, b, a * b, karatsuba_cold_work(a, b, cutoff_bits=cutoff))
            hints = PlannerCacheSynopsis.build_from_cache(source)
            if name == "four":
                # Removing elapsed-time pressure only selects the replay partition.
                plan = Phase4Planner(profile=profile, clock_ns=lambda: 0, budget_fraction=1).plan(
                    x, y, source, synopsis=hints
                )
                assert plan is not None
                for trial in range(8):
                    views = [SnapshotWarmView, SnapshotReplayView]
                    if trial % 2:
                        views.reverse()
                    for cls in views:
                        view = cls(source)
                        start = perf_counter_ns()
                        result = phase4_multiply_iterative(
                            -x, y, view, synopsis=hints, forced_plan=plan
                        )
                        duration = perf_counter_ns() - start
                        assert result == -x * y
                        assert view.exec_hits == (4 if cls is SnapshotWarmView else 0)
                        writer.writerow(
                            [name, cutoff, trial, cls.__name__, duration, view.exec_hits, 0, 0]
                        )
            else:
                # A frozen cache keeps discovery inputs identical across retries.
                circuit = Phase4Circuit(profile)
                arms = [
                    ("circuit", circuit, SnapshotWarmView(source)),
                    ("control", Phase4Planner(profile=profile), SnapshotWarmView(source)),
                ]
                for trial in range(40):
                    arms.reverse()
                    for label, planner, view in arms:
                        start = perf_counter_ns()
                        result = phase4_multiply_iterative(
                            x, -y, view, synopsis=hints, planner=planner
                        )
                        duration = perf_counter_ns() - start
                        assert result == -x * y
                        writer.writerow(
                            [
                                name,
                                cutoff,
                                trial,
                                label,
                                duration,
                                view.exec_hits,
                                circuit.attempts if planner is circuit else trial + 1,
                                circuit.bypasses if planner is circuit else 0,
                            ]
                        )
            assert source.exec_hits == source.plan_hits == 0
            assert all(
                entry.exec_hits == entry.plan_hits == 0 for _, entry in source.entries_snapshot()
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("profiles", type=Path)
    controls(parser.parse_args().profiles)
