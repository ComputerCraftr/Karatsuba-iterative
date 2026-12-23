# Adaptive multiplication benchmark

See the [phase ledger](phase-reconciliation/README.md) for calibration, cache policy and hardening results.
This directory contains summaries and reproduction steps. Keep raw samples and machine-specific profiles
in a separate results directory. Historical sample links point to revision `6097f3c`. To run the
analysis example below, first export its input from a full clone.

```sh
git show 6097f3c:benchmarks/results/full.json.gz > full.json.gz
```

The new adaptive engine used **31.7% less time cold** and **50.1% less time warm** than the adaptive engine at `f76f271`. Both groups passed the target of a repeatable improvement in one group and no slowdown above 5% in either group.

This compares two Python implementations on one machine. For independent 4,096-bit inputs, native multiplication took 8.64 µs and the new adaptive engine took 486 µs. Exact cache hits were the exception.

## Timing ratios

Each entry is the geometric mean of candidate time divided by original time for matched cases. Lower is faster. Each case uses the median of independent samples. Cold and warm are separate, equally important gates.

| Run | Cases | Samples per case | Cold | Warm | Warm excluding exact repeats |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Full matrix](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/full.json.gz) | 400 | 5 | 0.683 | 0.499 | 0.457 |
| [Repeat](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/repeat.json.gz) | 400 | 9 | 0.659 | 0.481 | 0.439 |
| [Fresh validation seeds](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/validation.json.gz) | 160 | 9 | 0.626 | 0.450 | 0.413 |
| [16-bit cutoff sample](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/cutoff16.json.gz) | 40 | 5 | 0.635 | 0.556 | 0.533 |

The full matrix had 120 cold and 280 warm cases. Its median within-case absolute deviation divided by the case median was 1.9% cold and 1.7% warm for the original, and 2.8% cold and 2.5% warm for the candidate. Seven adaptive cases slowed by more than 10%. None did on the repeat. The one such case on fresh seeds, a 128-bit 4:1 cold product, went from 1.16× to 0.57× on a [41-sample recheck](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/short.json.gz). Treat individual short timings cautiously.

## Example at 4,096 bits

Times in microseconds are medians across five seed medians. All engines used the same inputs. The original fixed memo engine is included for historical comparison.

| Engine | Cold 1:1 | Exact repeat | Aligned low half | Off-center low block | Unrelated warm cache |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original adaptive | 759.46 | 3.09 | 2073.55 | 3276.81 | 1116.97 |
| New adaptive | 486.11 | 2.48 | 431.62 | 578.55 | 674.16 |
| Original fixed memo | 959.42 | 2.58 | 635.42 | 942.25 | 943.58 |
| New Phase 4 | 485.18 | 1.92 | 1640.37 | 1618.89 | 1717.61 |
| Fixed Karatsuba | 234.42 | 233.19 | 241.03 | 236.29 | 230.53 |
| Fixed Toom-3 | 513.21 | 510.50 | 509.96 | 511.61 | 503.62 |
| Native Python | 8.64 | 8.59 | 8.56 | 8.66 | 8.61 |

Phase 4 took 0.402× its original cold time and 0.223× its original warm time. Searching for interior matches still costs more than ordinary adaptive multiplication on many inputs. Fixed Toom-3 measured 1.058× its original warm time in the first run and 0.993× on the [15-sample fixed-engine repeat](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/fixed.json.gz). Fixed Karatsuba measured 1.025× and 0.964× respectively. These fixed engines do not use the preload.

## Method

- Compare `f76f271` with `6422690` using CPython 3.14.10 on Linux x86-64, AMD Ryzen 9 5900XT. Runs used one process at a time. Measurements were paired by input, with separate runs for each revision. They were not interleaved per operation.
- The main cutoff was 128 bits. Widths were 128, 256, 512, 1,024, 1,536, 2,048, 4,096 and 8,192 bits. Cold cases used random operands at 1:1, 2:1 and 4:1. Warm cases used exact repeats, one shared operand, aligned low halves, off-center low or high blocks, unrelated entries and multiple interior blocks.
- A fresh cache was preloaded before each sample. Setup is recorded separately. Adaptive timing includes an exact check and building a full width synopsis on misses for both versions. This exercises batch-style hints and includes the cost of scanning the preloaded cache. The default recent-entry shortcut does not scan it. Each timed result was checked against Python multiplication afterward.
- Timing used no optional stats object. The cache's own access counters remained on in both versions. [Separate diagnostics](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/diagnostics.jsonl) record planner nanoseconds, probes, hits, peak entry count, depth and chosen shifts. The cache only grows during these cases. At 4,096 bits with a cached low half, the planner chose Karatsuba at 2,048 bits, then Toom-3 on children.
- Tuning compared search thresholds from 256 to 1,024 bits and budgets of two to eight hinted widths using seeds 42, 84 and 123. The selected pair was 768 bits and three widths. Seed 1001 diagnostics exposed a cost-model bias, so a fresh validation run used 2001 and 2002 after tuning. The extra cutoff sample used seed 42 and sizes through 1,024 bits.

## Reproduce

Run from the repository root with the development environment active. Use the same benchmark driver for both revisions. The archived gzip files each contain JSON objects named `original` and `final`, with environment metadata, invocation arguments and raw nanosecond samples. Local paths have been shortened.

```sh
base=$(mktemp -d)
git archive f76f271 | tar -x -C "$base"
PYTHONPATH="$base" python benchmarks/compare.py --revision "$(git rev-parse f76f271)" \
  --engines native fixed toom memo adaptive phase4 --output original.json
python -m benchmarks.compare --output final.json
python -m benchmarks.compare --engines adaptive --runs 9 --seeds 2001 2002 --output validation.json
python -m benchmarks.diagnostics > diagnostics.jsonl
```

Use the following to verify the adaptive ratios from the archive.

```python
import gzip
import json
from statistics import geometric_mean

with gzip.open("full.json.gz", "rt") as stream:
    runs = json.load(stream)


def medians(name):
    return {
        (row["bits"], row["seed"], row["workload"]): row["median_ns"]
        for row in runs[name]["rows"]
        if row["engine"] == "adaptive"
    }


old, new = medians("original"), medians("final")
assert old.keys() == new.keys()
for group in ("cold", "warm"):
    print(group, geometric_mean(new[k] / old[k] for k in old if k[2].startswith(group)))
```
