# Recursive adaptive multiplication

**The recursive API reduced two-call time by 17.7–18.3% at cutoff 128 and 7.2–8.2% at cutoff 1024 versus iterative adaptive** across all workloads. The comparisons below use the same cache policy, search rules and arithmetic cutoff. Fixed Karatsuba was still faster in aggregate, and native multiplication was fastest for independent inputs. The new API is optional. The iterative and fixed implementations are unchanged.

## Why the 4:1 result changed

At cutoff 1024 the shorter operand of every 4:1 case fits the base case. The [recursive API](../../../karatsuba/adaptive_recursive.py) now checks the root cache and arithmetic cutoff before creating recursive state. It still writes a cacheable root with the original work estimate. This reduced 4:1 total time by 11.5–13.3% versus current iterative adaptive and 24.1–24.6% versus the [earlier exact-only prototype](../matched/README.md). At cutoff 128 the 4:1 cases require splitting. They took 16.6–18.1% less time than iterative but 8.2–9.3% more than the prototype that skips candidate search.

An initial run at `2591712` exposed slower exact root repeats even with faster two-call totals. Moving closure creation into the non-base helper also removed that regression. The final four passes show 2.1–5.0% lower time for the second call on root repeats.

## What was preserved

The engine takes recent widths once per nontrivial call or uses the caller's synopsis. Each non-base node calls the same split chooser as iterative adaptive. Eligible descendants can change their own split to reach a retained product. Both paths use canonical magnitudes, restore signs at the Toom −1 evaluation and root, and apply the same floor to descendants. The recursive function records its own statistics. Its explicit stack counters stay unused.

For each pass both adaptive engines reused all six eligible descendant targets at cutoff 128 and all three at cutoff 1024. The three other 4096-bit cases at cutoff 1024 have a 448-bit target below the 768-bit admission floor. The [fixture](../../populated_cases.py) creates those keys with a real earlier multiplication. The no-share control yielded zero prior hits. In every row the recursive and iterative engines agreed on ordered split counts, prior execution and planner keys, probe counts, entry counts and retained bytes. Statistics and uninstrumented runs produced matching cache snapshots.

## Paired ratios

[Per-pair results](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/lean-adaptive/pairs.csv) include the two call medians, median and sum of trial totals, ratios to each comparator and separate hit and retention data. Each table cell lists the development pass, its reverse, the second seed set and its reverse. Ratios divide the recursive measurement by the indicated comparator. Values below one favor recursion. Each trial uses the same inputs across all arms. We take the median of paired ratios within each case, then the geometric mean across cases.

The original group has 36 pairs per cutoff from the [populated-cache audit](../populated/README.md). The full group adds 18 swapped root and uneven controls. Workload-specific rows overlap these groups. The last column sums distinct prior execution keys per pair for the first pass. The matched comparator is the earlier mixed recursive exact-only kernel with full reads and writes.

| Cutoff | Group | Call 1 / iterative | Call 2 / iterative | Total / iterative | Total / fixed | Total / matched | Prior hits |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 128 | original | 0.803 / 0.804 / 0.808 / 0.807 | 0.839 / 0.843 / 0.845 / 0.847 | 0.822 / 0.826 / 0.828 / 0.828 | 1.179 / 1.190 / 1.208 / 1.196 | 1.154 / 1.155 / 1.163 / 1.154 | 24 |
| 128 | all | 0.803 / 0.806 / 0.808 / 0.806 | 0.847 / 0.855 / 0.855 / 0.854 | 0.817 / 0.823 / 0.823 / 0.823 | 1.154 / 1.167 / 1.180 / 1.166 | 1.115 / 1.116 / 1.124 / 1.114 | 42 |
| 128 | 4to1 | 0.810 / 0.817 / 0.817 / 0.814 | 0.832 / 0.852 / 0.846 / 0.847 | 0.819 / 0.834 / 0.829 / 0.829 | 1.638 / 1.675 / 1.647 / 1.604 | 1.088 / 1.086 / 1.093 / 1.082 | 6 |
| 128 | 2to1 | 0.794 / 0.798 / 0.798 / 0.795 | 0.813 / 0.819 / 0.818 / 0.817 | 0.801 / 0.810 / 0.805 / 0.804 | 1.572 / 1.601 / 1.603 / 1.572 | 1.057 / 1.058 / 1.061 / 1.050 | 6 |
| 128 | descendant | 0.800 / 0.797 / 0.801 / 0.805 | 0.837 / 0.832 / 0.834 / 0.842 | 0.819 / 0.817 / 0.820 / 0.825 | 1.481 / 1.481 / 1.499 / 1.492 | 1.130 / 1.131 / 1.141 / 1.127 | 6 |
| 128 | no-share | 0.808 / 0.808 / 0.810 / 0.810 | 0.832 / 0.839 / 0.843 / 0.846 | 0.821 / 0.826 / 0.829 / 0.829 | 1.173 / 1.187 / 1.216 / 1.202 | 1.151 / 1.154 / 1.167 / 1.156 | 0 |
| 128 | root-hit | 0.800 / 0.812 / 0.808 / 0.805 | 0.956 / 0.970 / 0.968 / 0.950 | 0.801 / 0.814 / 0.810 / 0.807 | 0.525 / 0.529 / 0.542 / 0.540 | 0.985 / 0.986 / 0.994 / 0.984 | 6 |
| 1024 | original | 0.916 / 0.909 / 0.922 / 0.912 | 0.947 / 0.952 / 0.949 / 0.945 | 0.934 / 0.935 / 0.938 / 0.931 | 2.611 / 2.598 / 2.509 / 2.474 | 1.347 / 1.345 / 1.356 / 1.342 | 12 |
| 1024 | all | 0.906 / 0.904 / 0.916 / 0.904 | 0.935 / 0.943 / 0.941 / 0.933 | 0.919 / 0.923 / 0.928 / 0.918 | 2.151 / 2.150 / 2.080 / 2.055 | 1.168 / 1.167 / 1.177 / 1.168 | 21 |
| 1024 | 4to1 | 0.863 / 0.871 / 0.880 / 0.862 | 0.876 / 0.887 / 0.890 / 0.879 | 0.867 / 0.880 / 0.885 / 0.870 | 1.613 / 1.622 / 1.613 / 1.614 | 0.754 / 0.754 / 0.758 / 0.759 | 0 |
| 1024 | 2to1 | 0.873 / 0.893 / 0.900 / 0.885 | 0.896 / 0.908 / 0.913 / 0.904 | 0.884 / 0.900 / 0.906 / 0.893 | 1.691 / 1.732 / 1.729 / 1.708 | 0.929 / 0.937 / 0.945 / 0.940 | 3 |
| 1024 | descendant | 0.922 / 0.912 / 0.918 / 0.907 | 0.946 / 0.944 / 0.948 / 0.943 | 0.934 / 0.931 / 0.937 / 0.928 | 2.745 / 2.706 / 2.698 / 2.652 | 1.476 / 1.480 / 1.489 / 1.467 | 3 |
| 1024 | no-share | 0.919 / 0.907 / 0.916 / 0.913 | 0.948 / 0.963 / 0.946 / 0.940 | 0.936 / 0.941 / 0.931 / 0.928 | 2.608 / 2.605 / 2.528 / 2.510 | 1.321 / 1.327 / 1.332 / 1.316 | 0 |
| 1024 | root-hit | 0.919 / 0.916 / 0.927 / 0.917 | 0.963 / 0.979 / 0.972 / 0.950 | 0.920 / 0.919 / 0.929 / 0.917 | 1.142 / 1.137 / 1.046 / 1.034 | 0.970 / 0.962 / 0.973 / 0.968 | 6 |

## Example timings

Pass 3 on the original workloads, in microseconds. The columns are aggregated separately from per-pair medians, so the two displayed call times need not add to the total.

| Cutoff | Engine | First | Second | Total |
| ---: | --- | ---: | ---: | ---: |
| 128 | recursive | 180.77 | 212.93 | 394.78 |
| 128 | iterative | 223.71 | 252.14 | 476.89 |
| 128 | fixed | 165.69 | 160.18 | 326.78 |
| 128 | matched | 180.58 | 158.03 | 339.6 |
| 128 | native | 6.23 | 5.99 | 12.22 |
| 1024 | recursive | 31.32 | 47.14 | 79.04 |
| 1024 | iterative | 34.02 | 49.72 | 84.37 |
| 1024 | fixed | 17.2 | 14.29 | 31.54 |
| 1024 | matched | 30.68 | 27.53 | 58.24 |
| 1024 | native | 6.11 | 5.94 | 12.05 |

## Reproduction

The planner agent built the engine, the tooling agent verified parity and the research agent built the [driver](../../lean_adaptive.py) and ran the initial comparison. The integration lead added direct recursive statistics, isolated the root path and reran all passes on `1d6711ae97d674b089423c2518e08a6f9aaf356f`. The existing package sources apart from the new API export and implementation match `851d768`. Development and second-set seeds were also used during tuning, so these passes establish repeatability on the tested matrix.

The [first](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/lean-adaptive/pass1.json.gz), [reversed](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/lean-adaptive/pass2.json.gz), [second-set](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/lean-adaptive/pass3.json.gz) and [second-set reversed](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/lean-adaptive/pass4.json.gz) receipts include raw samples, exact keys, counters, the Python version and revision. Each trial begins with a fresh cache for each arm. Both calls share that cache. The five-arm order rotates through a seeded shuffle. Timing excludes cache creation, correctness checks and proof runs.

Use the pinned development environment on the measured revision. Recorded runs used CPython 3.14.10, AMD Ryzen 9 5900XT, powersave governor, CPU affinity 4. The commands require Bash and util-linux flock. Optionally set CPU to an allowed core for taskset pinning. Choose unused output names.

```bash
set -eu
export PYTHONHASHSEED=0
run=(python)
if [[ -n ${CPU:-} ]]; then run=(taskset -c "$CPU" python); fi
args=(-m benchmarks.lean_adaptive --revision "$(git rev-parse HEAD)")
lock="${TMPDIR:-/tmp}/karatsuba-benchmark.lock"
flock "$lock" "${run[@]}" "${args[@]}" --seeds 17001 17002 17003 --trials 20 --output pass1.json
flock "$lock" "${run[@]}" "${args[@]}" --seeds 17001 17002 17003 --trials 20 --reverse --output pass2.json
flock "$lock" "${run[@]}" "${args[@]}" --seeds 18001 18002 18003 --trials 30 --output pass3.json
flock "$lock" "${run[@]}" "${args[@]}" --seeds 18001 18002 18003 --trials 30 --reverse --output pass4.json
```
