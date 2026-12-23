# Release audit and higher Toom measurements

See the [supplemental measurements](supplement.md) for the unbounded production cache sweep, attribution of cold overhead and stronger asymmetric traps.

**Keep the fixed paths and leave dispatch unchanged.** The adaptive engine improved on the previous adaptive implementation but still took several times as long as fixed Karatsuba on many cold inputs. The cold shortcuts that closed this gap dropped products that subsequent calls could reuse. Toom-4 never beat the fastest existing path in this sweep.

## Reproduce

The measured benchmark revision is `0ccbb0811a70a9914819108e23300fde5ce69c17`. The production package tree `75ae4239d6c3a48b0cd31986803d84c64d734aa4` is identical to `6422690c20e7b54ffb90cb99797c515e8e502776`. The previous adaptive engine was `f76f271c3051d16e4440bb664fb0cf1d5f2fba0c`.

| Owner | Work |
| --- | --- |
| Research agent | [Public API comparisons and bounded cache audit](../../release_audit.py) |
| Integration lead | [Cache and dispatch experiments](../../ablations.py), verification and all timing runs |
| Planner agent | [Standalone Toom-4 and interpolation tests](../../toom4.py) |

Run from the repository root with the pinned development environment active. The driver needs the two historical Git objects, Git, Python, tar, flock, pgrep, and optionally taskset for CPU affinity. It refuses an occupied lock, a detected Python benchmark or nonempty output directory.

```sh
source .venv/bin/activate
benchmarks/run_release.sh benchmark-output
python -m pytest tests -q
python -m mypy --strict karatsuba tests benchmarks
ruff check .
ruff format --check .
```

The host used a Ryzen 9 5900XT, CPython 3.14.10, CPU 4, powersave governor and PYTHONHASHSEED=0. Runs were serial. Affinity does not isolate the core or fix its frequency. Comparisons pair identical input seeds across separate revision runs. Each gzip archive contains a JSON object keyed by raw output filename. Replay output paths are relative. Set `CPU` to an available core to use taskset affinity. The default uses the process affinity inherited from the caller.

## Cold gap against fixed Karatsuba

[Replay samples](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/release/replay.json.gz) use the earlier driver with a 128-bit cutoff, five runs, five seeds and eight sizes from 128 through 8,192 bits. The ratios below are geometric means of adaptive median time divided by fixed iterative Karatsuba median time across 40 paired cells per shape. The earlier driver includes an exact lookup and full synopsis preparation on misses, even on an empty cache.

| Operand length ratio | Recomputed from [earlier samples](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/full.json.gz) | Pinned replay |
| --- | ---: | ---: |
| 1:1 | 3.210× | 3.213× |
| 2:1 | 3.950× | 4.010× |
| 4:1 | 4.317× | 4.165× |

The [public API audit](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/release/audit.json.gz) uses the engine's default hint policy. It times nine samples per case, resets the cache between calls and excludes preload and output checks. It uses 42, 84, 123, 1001 and 1002 as seeds. The table shows median time across seed medians in microseconds. The cutoff is identical across custom engines within a row. Native Python has no configurable cutoff.

| Cutoff | Equal bits | Previous adaptive | Current adaptive | Fixed Karatsuba | Toom-3 | Native |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 128 | 1,024 | 151.75 | 96.05 | 29.16 | 35.72 | 1.02 |
| 128 | 2,048 | 247.25 | 165.78 | 86.32 | 112.64 | 2.86 |
| 128 | 4,096 | 755.60 | 489.09 | 238.04 | 511.36 | 8.73 |
| 128 | 8,192 | 3658.49 | 2335.20 | 693.35 | 561.08 | 27.00 |
| 1,024 | 1,024 | 3.34 | 2.71 | 1.32 | 1.34 | 1.06 |
| 1,024 | 2,048 | 20.88 | 17.07 | 6.76 | 8.03 | 2.85 |
| 1,024 | 4,096 | 95.53 | 71.84 | 20.80 | 35.38 | 8.71 |
| 1,024 | 8,192 | 115.85 | 94.46 | 64.15 | 56.10 | 26.99 |

Across the 20 cold cells per cutoff the current adaptive engine took 0.648× and 0.806× the previous adaptive time respectively. A cold improvement against the previous implementation does not establish parity with fixed dispatch.

## Warm behavior and cache pressure

Every timed output was checked against signed Python multiplication. Separate traces cross-checked the current engine's first recorded split against its actual first child. The previous revision lacks the split histogram, so the archive lists possible widths from its first child without assuming a unique answer.

- All 40 signed exact repeats hit at the root. Preloading only the low half caused a non-root hit on all 35 cases above the cutoff. The remaining five went directly to base multiplication. At 8,192 bits that half reduced the 128-cutoff median from 2,335 to 1,209 µs. At cutoff 1,024 it increased time from 94 to 334 µs. Reuse can trigger a more expensive tree.
- Signed 2:1 and 4:1 traps preloaded the low three eighths of the shorter operand pair. All 30 eligible 2:1 and 25 eligible 4:1 roots kept a midpoint Karatsuba split. At 8,192 bits, shifts were 2,048 and 1,024 bits respectively. Smaller descendants still hit on 15 and 5 cases respectively. The remaining roots were base cases.
- Production MemoCache is unbounded. The bounded experiment used an isolated 64-entry FIFO subclass and inserted distinct unrelated products across seven widths. It started half full or completely full. No planning or execution hit occurred on these calls. Timings include the subclass overhead. These are pressure measurements, not production eviction timings.

Median counters for one 8,192-bit call follow. Widths count distinct operand bit lengths initially and finally. All runs stayed at or below capacity. Each saturated case evicted an entry on every new admission.

| Cutoff | Entries | Widths | Execution probes | Planning probes | Evictions |
| ---: | --- | --- | ---: | ---: | ---: |
| 128 | 32 → 64 | 7 → 29 | 1,644 | 42 | 1,612 |
| 128 | 64 → 64 | 7 → 29 | 1,644 | 46 | 1,644 |
| 1,024 | 32 → 63 | 7 → 30 | 31 | 42 | 0 |
| 1,024 | 64 → 64 | 7 → 30 | 31 | 46 | 31 |

## Which costs matter

[Isolated measurements](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/release/ablations.json.gz) use sizes 2,048 through 16,384 bits, seeds 71, 83 and 101, one warm-up and nine rotated trials. Entries are geometric mean time ratios relative to the named control. Lower is faster.

| Experiment | Control | Cutoff 128 | Cutoff 1,024 |
| --- | --- | ---: | ---: |
| Reads on, all writes suppressed | Same subclass allowing all writes | 0.589 | 0.698 |
| Admit only when both operands reach twice the cutoff | Same subclass allowing all writes | 0.665 | 0.733 |
| Cache disabled | Fixed Karatsuba | 1.195 | 1.501 |
| Empty cache → fixed, save only root | Fixed Karatsuba | 1.037 | 1.168 |
| Empty cache → native through 8,192 bits, fixed above, save only root | Fixed Karatsuba | 0.104 | 0.614 |
| Filter stale widths, cached low half | Default adaptive | 1.002 | 1.032 |
| Filter stale widths, unrelated preload | Default adaptive | 1.044 | 1.314 |
| Slice longer side first, 2:1 with a whole cached chunk | Default adaptive | 0.717 | 1.045 |
| Same policy, 4:1 with a whole cached chunk | Default adaptive | 1.968 | 3.328 |
| Slice first, 2:1 with an off-center lure | Default adaptive | 1.474 | 1.903 |
| Slice first, 4:1 with an off-center lure | Default adaptive | 2.598 | 3.428 |

Cold writes yielded zero execution hits in this random sample. At 8,192 bits, seed 71, cutoff 128, the floor reduced admissions from 1,644 to 156. Suppressing writes isolated much of the cost. The residual includes frame handling, dispatch, probes and differences in tree shape. It cannot be attributed to frames alone.

Filtering rebuilt the live set inside the timed operation. With three expired hints ahead of a useful half-width, stale planning took 1.33× and 1.66× default time. Filtering recovered most of this loss but also cost time on unrelated entries. The empty-cache shortcuts retained exact repeats and respected existing preloads. A regression test shows that they failed to populate a child needed by a later call. Keep these policies experimental.

## Toom-4 scaling

[Raw Toom measurements](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/release/toom4.json.gz) cover three seeds, nine rotated repetitions per seed and two common cutoffs. The prototype evaluates at 0, ±1, ±2, 3 and infinity. It precomputes integer interpolation rows and checks every division for zero remainder. Signed, zero, uneven, tiny-cutoff and invalid interpolation cases have dedicated tests. No higher-Toom dispatch was added to the package.

Median microseconds at cutoff 1,024 follow. Fixed Toom-4 has no cache. Cold and warm use a fresh dictionary, with only the low quarter product preloaded for warm calls. Fixed Karatsuba and Toom-3 have no memo API. The last two timing columns are separate instrumented cold passes summed over the tree. Child sizes are operand bit lengths across the seven root evaluations and three seeds.

| Bits | Native | Fixed K2 | Toom-3 | Fixed T4 | Cold T4 | Warm T4 | Evaluation | Interpolation and assembly | Child bits |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 4,096 | 8.8 | 21.5 | 41.2 | 125.5 | 122.1 | 119.7 | 28.0 | 58.0 | 1,016–1,029 |
| 8,192 | 27.1 | 67.5 | 61.2 | 218.3 | 217.3 | 189.8 | 50.0 | 106.4 | 2,044–2,053 |
| 16,384 | 81.8 | 203.1 | 235.0 | 888.1 | 908.9 | 781.3 | 206.4 | 445.2 | 4,091–4,101 |
| 32,768 | 245.5 | 572.5 | 908.8 | 1,532 | 1,587 | 1,352 | 353.5 | 782.9 | 8,188–8,197 |
| 65,536 | 751.1 | 1,745 | 1,457 | 6,229 | 6,549 | 5,519 | 1,450 | 3,259 | 16,381–16,390 |
| 131,072 | 2,276 | 5,122 | 5,503 | 10,816 | 11,301 | 9,547 | 2,489 | 5,681 | 32,763–32,774 |

At 4,096 bits some evaluated children cross the 1,024-bit base threshold by just five bits. Raising the **common** cutoff to 1,032 brought fixed Toom-4 down to 35.7 µs, beating Toom-3 at 39.7 µs on all three seeds. Fixed Karatsuba still took 19.2 µs and native 8.7 µs. At the other five sizes Toom-4 still trailed Toom-3. There was no sustained crossover. Given the measured interpolation overhead, the experiment stopped at two schedules for arity four.
