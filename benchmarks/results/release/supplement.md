# Where cold time goes

**About half of the excess time was associated with writing products. No cold sibling started a cache-guided search.** At the 128-bit cutoff, 40 random equal-length cases produced 11,389 execution probes, zero hits and zero candidate probes. The engine takes width hints at the root. New siblings can find an exact product, but their writes do not rebuild that root synopsis. Production uses neither LRU eviction nor a live width index.

Keep fixed paths available. The data supports testing cheaper admission before adding another index. The [higher Toom results](README.md#toom-4-scaling) still show no sustained crossover through 131,072 bits. That finding applies only to the implementation, sizes and schedules tested.

## Separating dispatch from memoization

The archived 3.21× adaptive/fixed result is a geometric mean of time ratios. It includes an extra root check and synopsis construction by the replay driver. Its components cannot be added as percentages of that ratio. The same replay protocol in this follow-up gave 3.03×. The direct public API gave 3.11× over fixed on the same 40 inputs.

For an additive comparison, sum the median nanoseconds for each of the 40 cells, then divide each incremental difference by the total difference between ordinary adaptive and fixed. This weights larger, slower cells more. There are 21 rotated timings per mode, plus an untimed counter pass. Inputs match the five historical seeds and eight sizes from 128 to 8,192 bits.

| Mode | Mixed tree total, ms | Matched Karatsuba tree total, ms |
| --- | ---: | ---: |
| Fixed iterative Karatsuba | 5.485 | 5.672 |
| Adaptive frames with minimal midpoint selection and disabled cache | — | 8.726 |
| Adaptive engine with cache disabled | 8.307 | 9.591 |
| Execution reads enabled, inserts suppressed | 11.175 | 13.018 |
| Normal reads and writes | 16.930 | 20.826 |
| Skip reads and writes when either operand is under 256 bits | 11.795 | 15.272 |

- **Mixed tree.** The excess was 24.7% residual engine and tree differences, 25.1% enabling reads and the no-op insert path, and 50.3% admitting entries. Rounding affects the total.
- **Matched Karatsuba tree.** Disabling Toom kept the same frame count as fixed for every input. The excess was 20.2% residual frame and work accounting, 5.7% conventional split selection above a minimal midpoint callback, 22.6% read-side overhead and 51.5% writes.
- **Limits.** These are incremental timings, not pure instruction costs. The disabled path still calls a disabled cache method. The no-write subclass returns a sentinel and the minimal callback still calculates a midpoint. Inserts affect later dictionary misses and memory locality. The experiment cannot isolate Python frame dispatch alone.
- **Floor.** The two-sided floor cut aggregate mixed time by 30.3%. At 8,192 bits and seed 42 it reduced reads from 1,650 to 156. It also discards small products that a later call might need. It remains a benchmark option only.

## Unbounded production cache

Each 4,096-bit signed query started with fresh, unrelated products. Widths cycled through all 249 multiples of 16 from 128 to 4,096, including 384, 512 and 768. Setup was outside the timer. Each cell is the median of three seed medians, seven timed trials each. Both paths used the unchanged public MemoCache. Default samples recent entries. Full builds a complete synopsis inside the timer on every call.

| Initial products | Final products | Default µs | Full µs | Default planning probes |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 331 | 499 | 498 | 0 |
| 1 | 332 | 566 | 564 | 42 |
| 249 | 580 | 527 | 622 | 10 |
| 996 | 1,327 | 531 | 897 | 10 |
| 3,984 | 4,315 | 538 | 2,010 | 10 |
| 15,936 | 16,267 | 589 | 6,824 | 10 |

All calls had 331 execution probes, zero hits and zero evictions. The single entry was 128 bits, so it generated more eligible widths in descendants than the recent large entries at higher fills. Default time rose about 18% at the largest size versus empty. Rebuilding a full synopsis took about 11.6× the default end-to-end time there. Reuse a synopsis across a batch if a full scan is needed. There is no production saturation point or eviction threshold.

### Separate bounded FIFO experiment

The test subclass had a deliberately chosen 1,024-entry capacity. Each run began with 249 distinct limb widths and finished with 250. The query had zero hits. Starting one entry below capacity still caused 330 evictions, so the spare-headroom control matters.

| Start → end | Planning probes | Evictions | Median µs |
| --- | ---: | ---: | ---: |
| 624 → 955 | 14 | 0 | 750 |
| 1,023 → 1,024 | 101 | 330 | 1,001 |
| 1,024 → 1,024 | 100 | 331 | 996 |

The recent widths differed across fills, and the FIFO subclass has bookkeeping overhead. The timing differences are not exclusively eviction cost.

### Live width bitset

The separate prototype maintains occupancy bits and width reference counts on insert, discard and reset. Before each eligible split it filters stale batch hints to occupied, smaller widths. The measured calls include index maintenance for new products. The initial preload is excluded. In the 4,096-bit unrelated case it reduced planning probes from 65 to four. Across 2,048, 4,096 and 8,192 bits, the filtered implementation still took 1.54× default on misses and 1.51× on low-half hits. The stale unfiltered path took 1.03× and 1.45× respectively. Maintenance without filtering took 1.64× and 2.28×. The prototype did recover low-half hits hidden by three stale higher-ranked hints.

## Check the 1,536-bit example

Forcing only the first decision leaves children free to use either algorithm. The default rows use the public engine unchanged. All cases use signed inputs and check exact results. Hit rows preload only the low 512-bit pair. The midpoint control has that same preload. Values are median µs over three seeds with 18 rotated trials per seed.

| First split | Cutoff 128 | Cutoff 512 | Cutoff 1,024 |
| --- | ---: | ---: | ---: |
| Karatsuba 768 | 210.25 | 62.56 | 12.82 |
| Karatsuba 512 | 210.51 | 49.08 | 12.14 |
| Toom-3 512 with preload | 142.05 | 38.27 | 16.88 |
| Toom-3 512 without preload | 163.42 | 35.60 | 15.21 |
| Default with preload | 150.06 | 48.25 | 28.21 |
| Default without preload | 159.64 | 34.49 | 15.68 |

The default chose Toom-3 at 512 bits in all nine paired examples, even on a miss. At cutoff 128, the preloaded default was faster. At cutoff 1,024, the cached child avoided only one cheap base multiplication and planning made the warm call slower. Descendant reuse and evaluation growth also change the child count. The simplified power-law work estimates alone cannot rank the implementations.

At the 128-bit cutoff, a single conventional low-child hit beat an empty cache at 384, 512, 1,024 and 1,536 bits in the separate small-input sweep. It lost at 256 and 768 bits. At 128 bits there was no child. This does not support a universal lower break-even size.

The native loop measured 2.812, 2.817 and 3.247 µs per distinct equal-size product at 2,099, 2,100 and 2,101 bits, respectively. At 2,130 bits it measured 3.113 µs. These are batch timings with loop overhead, not a trace of CPython internals. The local step is consistent with a threshold hypothesis but cannot identify the internal algorithm.

## Stronger asymmetric traps

For each larger operand we cached the exact low pair at its own rounded Toom third. The shorter operand was 1,024 bits and the cutoff was 128. All three seeds per shape produced the correct negative product and the same decision.

| Input bits | Cached width | Chunks at that width | Actual root | Cached pair reused |
| --- | ---: | --- | --- | --- |
| 2,048 × 1,024 | 688 | 3 × 2 | Karatsuba 688 | Yes |
| 3,072 × 1,024 | 1,024 | 3 × 1 | Karatsuba 512 | No |
| 4,096 × 1,024 | 1,376 | 3 × 1 | Karatsuba 512 | No |

The engine rejects Toom when the shorter operand cannot occupy three chunks. It checks bit-length geometry, not arbitrary interior zero coefficients. This stronger lure changes the 2:1 Karatsuba width compared with the earlier three-eighths fixture.

## Archived warm and regression checks

Recomputing the [original full matrix](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/full.json.gz), [repeat](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/repeat.json.gz) and [fresh validation](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/validation.json.gz) after excluding exact-root repeats gives speedups of 2.19×, 2.28× and 2.42× over the prior adaptive engine. The 2.42× number applies to validation seeds only. Full-run speedups were 3.16× aligned low, 3.26× off-center low, 1.84× off-center high, 1.69× one repeated operand, 2.07× multiple interior blocks and 1.66× unrelated. Improvement on unrelated inputs shows why excluding exact hits alone cannot attribute the gain to descendant hits.

Seven original adaptive cells exceeded a 10% slowdown. These were cold 4:1 at 128, 1,536 and 2,048 bits on seed 84, exact repeats at 128/42, 256/123 and 1,024/123 bits/seed, and off-center high at 128 bits on seed 1001. None exceeded 10% in the repeat. The validation exception at 128 bits, cold 4:1 on seed 2002, also cleared on the 41-sample recheck.

## Reproduce

The integration lead ran the supplemental fixtures serially with Python 3.14.10, CPU 4 and hash seed zero. Benchmark code through `a7f056c88c63f6ed389adea4fd0ceba56e3ef034` includes the [cache sweep](../../cache_pressure.py), [split controls](../../split_costs.py) and [live index](../../live_widths.py). The production package tree is unchanged from `6422690`. [Compressed JSON](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/release/supplement.json.gz) contains samples and counters under pressure, costs and live.

```sh
source .venv/bin/activate
export PYTHONHASHSEED=0
flock -n "${TMPDIR:-/tmp}/karatsuba-benchmark.lock" python -m benchmarks.cache_pressure > pressure.json
flock -n "${TMPDIR:-/tmp}/karatsuba-benchmark.lock" python -m benchmarks.split_costs > costs.json
flock -n "${TMPDIR:-/tmp}/karatsuba-benchmark.lock" python -m benchmarks.live_widths > live.json
```

These commands require `flock` and write to the current directory. Set process affinity externally when desired, using an available core and `taskset` on Linux. Use a standalone process for each module. The forced-root, minimal midpoint and live-filter experiments temporarily replace the split callback only in that process. Each restores it immediately afterward. No production files or cache ownership rules change.
