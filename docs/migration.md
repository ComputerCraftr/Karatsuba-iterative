# Migrating from f76f271

| Removed or changed | Migration |
| --- | --- |
| `memo_karatsuba_multiply_*`, `adaptive_karatsuba_multiply_*` | Use `adaptive_multiply_iterative(x, y, cache)`. For Karatsuba only, set `toom3_min_bits` above both input lengths. The old fixed memo tree is discontinued. |
| `adaptive_multiply_recursive` | The name now selects the new recursive implementation with the same arguments as `adaptive_multiply_iterative`. Pass optional width hints with `synopsis=`. |
| `phase4_multiply_recursive` | Use `phase4_multiply_iterative`. Its planner returns a block plan or `None` for adaptive fallback. Optional arguments after stats are keyword-only. |
| `OneLevelPlanner`, `HybridPlanner`, `PlanningMode`, candidate helpers, plan records and planner constants | Use optional width hints and `toom3_min_bits`. Custom planner injection and forced full search are discontinued for the adaptive engine. |
| Old oracle and replay APIs | The [small exhaustive oracle](../tests/test_historical_splits.py) checks the current chooser. [Warm and replay views](../benchmarks/phase4_snapshots.py) support isolated benchmarks. Neither restores the old public planner API. |
| `StructuralCostModel` | Use `karatsuba_cold_work` for a fixed tree, `HybridMultiplicationStats` for observed splits and the [experimental profile](experiments.md) for measured prices. |
| `SubrangeFingerprintIndex`, fingerprint helpers and cached operand references | Use `SubrangeIndex.discover_matches` and read `match.value`. The result cap is `max_matches`. |
| `schoolbook_multiply` and `karatsuba_split_inputs_shift_subtract` | Use Python multiplication and `karatsuba_split_inputs`. |
| Cache options and width hints | Pass `enabled` and `is_plan_probe` by keyword. A synopsis now stores individual widths only. |
