"""Collect split and cache counters separately from comparative timing runs."""

import json

from benchmarks.compare import SIZES, calculate, cases
from karatsuba import (
    HybridMultiplicationStats,
    MemoCache,
    PlannerCacheSynopsis,
    adaptive_multiply_iterative,
)


def main() -> None:
    """Print one JSON record per workload using a validation seed."""
    for bits in SIZES:
        for label, x, y, pairs in cases(bits, 1001):
            cache = MemoCache(cutoff_bits=128)
            for a, b in pairs:
                calculate("adaptive", a, b, cache, cache.cutoff_bits)
            cache.reset_metrics()
            stats = HybridMultiplicationStats()
            hints = (
                PlannerCacheSynopsis.build_from_cache(cache) if cache.peek(x, y) is None else None
            )
            value = adaptive_multiply_iterative(x, y, cache, stats, synopsis=hints)
            assert value == x * y
            row = {
                "bits": bits,
                "workload": label,
                "planner_ns": stats.planner_time_ns,
                "plan_probes": cache.plan_probes,
                "plan_hits": cache.plan_hits,
                "execution_probes": cache.exec_probes,
                "execution_hits": cache.exec_hits,
                "peak_entries": len(cache),
                "max_depth": stats.max_tree_depth,
                "adaptive_choices": stats.adaptive_plans_selected,
                "splits": [
                    {"parts": kind, "width": shift, "count": count}
                    for (kind, shift), count in sorted(stats.split_counts.items())
                ],
            }
            print(json.dumps(row))  # noqa: T201


if __name__ == "__main__":
    main()
