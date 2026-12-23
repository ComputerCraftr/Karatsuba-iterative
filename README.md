# Karatsuba-iterative

This Python implementation multiplies signed integers with Karatsuba and Toom-3. The recursive and iterative adaptive engines can reuse products from earlier calls and from other branches of the same calculation.

Among the pure Python engines on ordinary independent integers, Python's built-in multiplication was fastest in the [recorded measurements](benchmarks/results/README.md). Use this package to study split selection, reuse and arithmetic work.

## Setup

Use Python 3.14. The checked environment uses Python 3.14.10, mypy 2.5.0 and Ruff 0.17.8.

```sh
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

## Optional native wheel

Build with CPython 3.14 development headers and a C++20 compiler. The core has no external arithmetic dependencies. Run the installed package outside the checkout or use isolated mode to avoid shadowing it with the source package.

```sh
KARATSUBA_REQUIRE_NATIVE=1 python -m pip install .
python -I -c "from karatsuba.native import Session; print(Session().stats()['limb_bits'])"
```

Use `KARATSUBA_PURE=1` to build a portable Python wheel. Without the extension, the native API uses Python multiplication and returns empty session statistics. The original Python engines and their caches remain independent.

```python
from karatsuba.native import Session, multiply

x, y = (1 << 8192) - 1, -(1 << 4096) + 3
assert multiply(x, y, algorithm="karatsuba") == x * y
session = Session(bits=64, cutoff=1024, floor=1024, max_bytes=1 << 20)
left = session.pack(x)
assert int(session.product(left, session.pack(y))) == x * y
session.freeze()
assert session.multiply(-y, x) == -x * y
```

- `multiply` is stateless. Choose `schoolbook`, `karatsuba`, `toom3`, experimental `toom4`, or the default `adaptive`. The recursive modes fall back to simpler splits for uneven inputs. The minimum effective cutoff is one limb. Targets without unsigned 128-bit arithmetic use 32-bit limbs.
- `Session` owns a FIFO cache. Both operands of a descendant must meet `floor` bits and `min_admit_limbs` limbs for probes and writes. Roots bypass those thresholds. Defaults are 256 entries, 8 MiB of operand and product data, a 256-bit floor and a 1,024-bit cutoff. `stats()["retained_bytes"]` excludes index storage, allocation overhead, packed values and scratch space.
- `split` accepts `Fixed` (Karatsuba), `ExactOnly` (conventional Karatsuba or Toom-3 with exact lookups) and `AdaptiveMask` (also consider recent cached widths at eligible nodes). `admission` accepts `Always`, `DepthCapped` with inclusive `max_depth`, `SecondMiss` with approximate hash history, and `ReadOnly`. All hits require full operand equality. `freeze()` retains reads and disables writes. `clear()` resets entries and counters while preserving policy.
- Python calls hold the GIL. C++ callers can share a frozen table via `MulContext::frozen_worker()` with separate scratch and counters per worker. These routines have data-dependent timing and memory access. Avoid using them for secret operands.

See the [native measurements](benchmarks/results/native/README.md) for the costs of conversion, reuse and competing libraries.

## Reuse a product

```python
from karatsuba import HybridMultiplicationStats, MemoCache, adaptive_multiply_iterative

cache = MemoCache(cutoff_bits=128)
a, b = (1 << 511) + 3, (1 << 511) + 7
adaptive_multiply_iterative(a, b, cache)

x, y = (1 << 1023) + a, (1 << 1023) + b
stats = HybridMultiplicationStats()
assert adaptive_multiply_iterative(x, y, cache, stats) == x * y
assert stats.split_counts[2, 512] == 1
assert adaptive_multiply_iterative(-y, x, cache) == -(x * y)
```

Both adaptive engines check each nonzero root before setting up child traversal. The cache stores magnitudes in canonical operand order. The engine restores signs for the result and for negative Toom evaluations. A miss at or below the cutoff uses Python multiplication. The minimum cutoff and the default cache cutoff are both 16 bits.

For adaptive descendants, both operand magnitudes must reach `cache.min_cache_bits` before the engine probes, scores a cached product or writes a result. The default is `min(768, 2 * max(cutoff_bits, 16))` at cache construction. Smaller children still use the same arithmetic cutoff. Skipped lookups do not increment probe counters. Root calls, direct cache operations and Phase 4 block lookups remain eligible at any size. Pass `MemoCache(cutoff_bits=128, min_cache_bits=0)` to admit every child, or choose another nonnegative floor for your workload. The [admission audit](benchmarks/results/admission/README.md) measures cold and warm performance against fixed Karatsuba and the prior adaptive engine.

For larger inputs, the engine uses a mask and shifts to split each operand into two or three parts. It defaults to a midpoint Karatsuba split, or balanced Toom-3 when both operands have at least 512 bits and the split is legal. Set `toom3_min_bits` to change that threshold.

When both operands have at least 768 bits, the planner can try up to three hinted widths and their corresponding high and low splits. It verifies the actual subproducts, credits hits at the conventional split too, and changes the split only for lower estimated work. All children repeat the same decision process. The work estimate is a heuristic.

By default, hints come from the four most recent insertions at the start of a nontrivial call. For a batch with many preloaded entries, build `PlannerCacheSynopsis.build_from_cache(cache)` and pass it as `synopsis=`. This ranks widths across the whole cache. Rebuild it to include new widths. A stale hint cannot supply a product. Exact lookups always see the current cache.

Cache growth is unbounded. Reuse one cache per workload and use `discard(x, y)`, `clear_entries()` or `reset_all()` to release entries. Pass `enabled=False` to measure without reuse.

## Choose an engine

| Use case | Entry point |
| --- | --- |
| Per-node adaptive splitting with recursive calls | `adaptive_multiply_recursive` |
| Per-node adaptive splitting with an explicit stack | `adaptive_multiply_iterative` |
| Repeated interior blocks that justify an extra search | `phase4_multiply_iterative` |
| Fixed Karatsuba without caching | `karatsuba_multiply_iterative` or `karatsuba_multiply_recursive` |
| Fixed Toom-3 with Karatsuba fallback | `toom3_multiply_iterative` or `toom3_multiply_recursive` |

Both adaptive functions accept the same arguments and share `MemoCache` entries. Use `adaptive_multiply_recursive(x, y, cache)` to try the [measured recursive path](benchmarks/results/lean-adaptive/README.md). It checks base cases before setting up recursion. Use the iterative version when Python recursion depth is a concern. Both record split counts and tree depth when given `HybridMultiplicationStats`. Explicit stack counters apply only to the iterative version.

## Breaking changes from f76f271

| Removed or changed | Migration |
| --- | --- |
| `memo_karatsuba_multiply_*`, `adaptive_karatsuba_multiply_*` | Use `adaptive_multiply_iterative(x, y, cache)`. For Karatsuba only, set `toom3_min_bits` above both input lengths. The old fixed memo tree is discontinued. |
| `adaptive_multiply_recursive` | The name now selects the new recursive implementation with the same arguments as `adaptive_multiply_iterative`. Pass optional width hints with `synopsis=`. |
| `phase4_multiply_recursive` | Use `phase4_multiply_iterative`. Its planner returns a block plan or `None` for adaptive fallback. Optional arguments after stats are keyword-only. |
| `OneLevelPlanner`, `HybridPlanner`, `PlanningMode`, candidate helpers, plan records and planner constants | Use optional width hints and `toom3_min_bits`. Custom planner injection and forced full search are discontinued for the adaptive engine. |
| Exhaustive oracles, snapshot replay views and `StructuralCostModel` | Use the baseline revision for historical comparisons. Use `karatsuba_cold_work` for fixed-tree work and `HybridMultiplicationStats` for actual splits. |
| `SubrangeFingerprintIndex`, fingerprint helpers and cached operand references | Use `SubrangeIndex.discover_matches` and read `match.value`. The result cap is `max_matches`. |
| `schoolbook_multiply` and `karatsuba_split_inputs_shift_subtract` | Use Python multiplication and `karatsuba_split_inputs`. |
| Cache options and width hints | Pass `enabled` and `is_plan_probe` by keyword. A synopsis now stores individual widths only. |

## Verification

```sh
python -m mypy --strict karatsuba tests benchmarks
ruff check .
ruff format --check .
python -m pytest tests
python -m pytest benchmarks --benchmark-only
python -m benchmarks.diagnostics
```

Ruff enables all stable rules with documented exclusions for formatter conflicts and test conventions. The benchmarks run separately from the default pytest suite. See the [benchmark report and raw samples](benchmarks/results/README.md) for inputs, timing boundaries and reproduction commands.

See the [release audit and Toom-4 measurements](benchmarks/results/release/README.md) for the pinned cold comparison, bounded cache experiments and experimental dispatch results.

The [cross-call audit](benchmarks/results/cross-call/README.md) measures two distinct multiplications starting with an empty cache and verifies which products the second call actually reused.
