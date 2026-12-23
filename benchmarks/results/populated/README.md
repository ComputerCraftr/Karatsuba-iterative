# Populated-cache search on a second multiplication

**Exact-only was the fastest primed arm at both cutoffs.** Full search took 21–22% longer than exact-only on Call 2 at cutoff 128 and 43–44% longer at cutoff 1024. Root-only missed all nine extra execution hits found by full search per pass. No primed policy reached fixed Karatsuba parity on total time across this matrix. These are benchmark experiments. Production algorithms and defaults are unchanged.

## Measured pairs

Read [per-pair results](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/populated/pairs.csv) or the raw [first pass](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/populated/pass1.json.gz) and [reversed pass](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/populated/pass2.json.gz). Each CSV row identifies the pass, cutoff, width, seed, workload and arm. It includes median times, the sum of all 18 paired totals in nanoseconds, and medians of ratios computed within each trial. Raw JSON includes both times, their sum, execution and planner keys, probe counts and each adaptive split in execution order with root depth 1. Timing excludes snapshots, width hints, checks and the separate proof replay.

The table gives geometric means over 36 matched pairs per cutoff, equally weighted. Each time is a geometric mean of per-pair medians in microseconds. Each ratio is a geometric mean of per-pair median ratios. The two values are forward and reversed passes. Total is measured as Call 1 plus Call 2 within the same trial before aggregation. The last columns sum unique prior execution keys per pair and planner probes in one proof replay per pair. Counts agreed across passes. Fixed and native have no memoization.

| Cutoff | Arm | Call 1 µs | Call 2 µs | Total µs | Call 2 / empty | Call 2 / exact | Total / fixed | Prior hits | Plan probes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 128 | empty | 243.36 / 243.98 | 239.76 / 244.91 | 484.21 / 489.87 | 1.00 / 1.00 | 1.05 / 1.08 | 1.40 / 1.42 | 0 | 0 |
| 128 | exact-only | 243.36 / 243.98 | 227.34 / 227.28 | 472.05 / 473.12 | 0.95 / 0.93 | 1.00 / 1.00 | 1.36 / 1.37 | 18 | 0 |
| 128 | root-only | 243.36 / 243.98 | 251.84 / 251.44 | 496.72 / 497.11 | 1.05 / 1.03 | 1.11 / 1.11 | 1.43 / 1.43 | 18 | 340 |
| 128 | full | 243.36 / 243.98 | 276.62 / 275.82 | 521.80 / 521.89 | 1.15 / 1.13 | 1.22 / 1.21 | 1.51 / 1.51 | 24 | 1214 |
| 128 | fixed | 173.59 / 173.44 | 172.30 / 171.94 | 346.37 / 346.16 | 0.72 / 0.70 | 0.76 / 0.76 | 1.00 / 1.00 | 0 | 0 |
| 128 | native | 6.08 / 6.08 | 6.24 / 6.25 | 12.33 / 12.34 | 0.03 / 0.03 | 0.03 / 0.03 | 0.04 / 0.04 | 0 | 0 |
| 1024 | empty | 36.23 / 36.23 | 34.71 / 35.98 | 71.13 / 72.54 | 1.00 / 1.00 | 0.98 / 1.02 | 2.13 / 2.16 | 0 | 0 |
| 1024 | exact-only | 36.23 / 36.23 | 35.28 / 35.19 | 71.87 / 71.69 | 1.02 / 0.98 | 1.00 / 1.00 | 2.15 / 2.14 | 9 | 0 |
| 1024 | root-only | 36.23 / 36.23 | 42.15 / 41.93 | 78.72 / 78.51 | 1.21 / 1.17 | 1.19 / 1.19 | 2.36 / 2.34 | 9 | 198 |
| 1024 | full | 36.23 / 36.23 | 50.90 / 50.38 | 88.11 / 87.55 | 1.47 / 1.40 | 1.44 / 1.43 | 2.64 / 2.61 | 12 | 437 |
| 1024 | fixed | 16.57 / 16.63 | 16.72 / 16.78 | 33.36 / 33.48 | 0.48 / 0.47 | 0.47 / 0.48 | 1.00 / 1.00 | 0 | 0 |
| 1024 | native | 6.05 / 6.00 | 6.13 / 6.12 | 12.18 / 12.13 | 0.18 / 0.17 | 0.17 / 0.17 | 0.37 / 0.36 | 0 | 0 |

## Which keys changed the split?

Each adaptive trial timed one actual first multiplication from an empty cache. Each primed arm received an independent deep copy including entries, per-entry hits, access epochs, aggregate counters, admission settings and insertion order. Each copy supplied its own recent hints. Empty discarded that state for Call 2. Exact-only kept the default arithmetic splits and all execution lookups but suppressed candidate search. Root-only allowed search on the first split. Full allowed the usual search at every eligible node. Empty retained normal search eligibility and made zero candidate probes on both calls. Exact-only made zero candidate probes too.

The [fixture](../../populated_cases.py) uses the [two-call inputs](../../cross_call.py) at 2048 and 4096 bits, including low and high blocks, an interior quarter, the midpoint and an unrelated control. Call 2 swaps the corresponding operands and sign position. Both full roots differ. No product is manually inserted. The unrelated control had zero prior execution hits. Credit is limited to an exact magnitude key stored by Call 1. Hits on a newly computed Call 2 key and planning hits earn no execution credit.

The earlier interior quarter was never a separate product. The new descendant control at 4096 and 8192 bits puts the high chunk of Call 1's high chunk into the low bits of Call 2's Toom evaluation at −1. Its middle chunk is chosen so that low minus middle plus high has exactly the intended value. The root cannot see the shared product directly. Only this control uses 8192 bits.

| Bits | Cutoff | Root Toom shift | Evaluation split, exact → full | Prior target hits, root-only / full |
| ---: | ---: | ---: | ---: | ---: |
| 4096 | 128 | 1376 | 416 → 448 | 0 / 3 |
| 4096 | 1024 | 1376 | 416 → 416 | 0 / 0 |
| 8192 | 128 | 2736 | 864 → 896 | 0 / 3 |
| 8192 | 1024 | 2736 | 864 → 896 | 0 / 3 |

The 448-bit target falls below the 768-bit admission floor at cutoff 1024. Root-only had 21 and 9 successful planner probes at the two cutoffs but changed no splits relative to exact-only. Full recorded 27 and 12 planner hits and changed the tree in six and three cases respectively. Public API replays without the benchmark controller matched the full arm's prior keys, probe counts and split counts for every pair.

## Narrower search follow-up

The 8192-bit cases at cutoff 128 had 377 full-search probes for three useful changes, all at depth two. This motivated one size gate. It requires both operands to reach 1024 bits before candidate search, leaving all execution lookups unchanged. The follow-up replaced root-only in the rotation and reran the other arms as controls. See the [gate pairs](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/populated/gate-pairs.csv), [first pass](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/populated/gate1.json.gz) and [reversed pass](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/populated/gate2.json.gz).

At cutoff 128 the gate reduced total probes from 1214 to 974. All 240 avoided probes came from the 8192-bit descendant control. On those three pairs Call 2 took 0.899 / 0.902 times full search and 1.041 / 1.045 times exact-only. Across all sizes it was effectively tied with full search. At cutoff 1024 split nodes already exceed the gate, so both policies issued 437 probes. The gate retained every measured prior hit. This targeted check cannot establish that all smaller searches are dispensable.

## Reproduction and limits

The research agent owned the [runner](../../populated_cache.py) and primary passes at `862f7831f55a21717fd26bf210d9d25c9deef771`. The integration lead owned the descendant fixture at `4b11440`, replay verification and follow-up at `caacc2443e50e4692e91e683906273a9f982ab04`. Both revisions use the package and dependencies from `851d768`. Runs used CPython 3.14.10, AMD Ryzen 9 5900XT, powersave governor, affinity 4 and hash seed zero. Receipt commands retain output basenames only.

Run from each measured revision with its pinned Python environment active. Use Bash and util-linux flock. Set CPU to an allowed core for taskset affinity. Keep the runs serial. Use the first revision with an empty extra argument array and the second with `extra=(--size-gate)`.

```bash
set -eu
export PYTHONHASHSEED=0
run=(python)
if [[ -n ${CPU:-} ]]; then run=(taskset -c "$CPU" python); fi
extra=()
if [[ $(git rev-parse HEAD) == caacc2443e50e4692e91e683906273a9f982ab04 ]]; then extra=(--size-gate); fi
args=(-m benchmarks.populated_cache --revision "$(git rev-parse HEAD)" --seeds 17001 17002 17003 --trials 18)
lock="${TMPDIR:-/tmp}/karatsuba-benchmark.lock"
flock "$lock" "${run[@]}" "${args[@]}" "${extra[@]}" --output pass1.json
flock "$lock" "${run[@]}" "${args[@]}" "${extra[@]}" --reverse --output pass2.json
```

Each seeded shuffle rotates the three Call 1 anchors and six Call 2 arms through all positions. The second pass reverses each starting order. All adaptive arms pay a shared Python controller cost per split, so comparisons to native and fixed include that overhead. The runner temporarily wraps module functions and is intended for a single process without concurrent multiplication. The measured operands are synthetic and the admission gate follow-up uses the same seeds.
