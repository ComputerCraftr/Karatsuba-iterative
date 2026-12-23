# Where exact-only multiplication spends time

**Keep the recursive backend experimental.** Across the original [populated-cache workloads](../populated/README.md), recursive mixed splitting with exact reads and writes reduced two-call time by 20–21% versus public exact-only at cutoff 128 and 10–11% at cutoff 1024. It matched the exact engine's stored keys, work and later reuse. It still missed the off-center products found by adaptive search, and it slowed 4:1 pairs at cutoff 1024 by 5–8% versus public exact-only. Native Python `*` was fastest on the tested stateless inputs.

## Revisiting the fixed comparison

These ratios divide total pair time by public fixed Karatsuba. Each entry shows the first pass, reversed pass and held-out seeds.

| Engine | Cutoff 128 | Cutoff 1024 |
| --- | ---: | ---: |
| Earlier exact-only measurement | 1.36 / 1.37 | 2.15 / 2.14 |
| Public exact-only, conventional mixed tree | 1.25 / 1.16 / 1.24 | 2.10 / 2.08 / 1.98 |
| Public exact-only, forced K2 tree | 2.11 / 1.99 / 2.07 | 2.04 / 2.00 / 1.98 |
| Recursive K2, full exact reads and writes | 1.58 / 1.43 / 1.53 | 1.73 / 1.72 / 1.67 |
| Recursive mixed, full exact reads and writes | 1.01 / 0.92 / 0.99 | 1.86 / 1.84 / 1.78 |

The earlier harness wrapped every adaptive split in a controller, cloned the first cache before Call 2 and shared one adaptive Call 1 timing between arms. This runner uses consecutive calls on the same cache, with an empty synopsis for public exact-only. Both use the original 36 workload/size/seed pairs per cutoff. The numbers depend on harness and run conditions. Fixed pair time at cutoff 128 varied from 341 to 379 µs across the original two passes. The held-out run gave 348 µs. These results establish neither a theoretical lower bound nor a repeatable advantage over fixed at cutoff 128.

## Matching the work

The [single recursive kernel](../../matched_exact.py) takes the same tree choice on both calls. It uses 16-bit limbs, stops when either operand reaches the effective cutoff, visits low, sum and high for K2 and evaluates Toom-3 at zero, one, minus one, two and infinity. It uses the public interpolation and cache methods. Both tree modes propagate the sum of leaf limb products. A cached child contributes its recorded recomputation work. The floor, canonical magnitude keys, sign handling and always-eligible nonzero root match the public exact engine.

Here is Call 1 for seed 17001 on the low-block inputs. The 8192-bit row uses the nested fixture. Leaf work sums products of operand limb counts and does not measure interpolation or Python overhead.

| Bits | Cutoff | Fixed splits | Fixed leaves | Fixed work | Mixed K2 | Mixed Toom-3 | Mixed leaves | Mixed work |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2048 | 128 | 70 | 141 | 5308 | 25 | 6 | 75 | 4306 |
| 2048 | 1024 | 2 | 5 | 11394 | 0 | 1 | 5 | 9203 |
| 4096 | 128 | 197 | 395 | 16000 | 100 | 6 | 225 | 12699 |
| 4096 | 1024 | 7 | 15 | 34246 | 0 | 6 | 25 | 20827 |
| 8192 | 128 | 575 | 1151 | 47958 | 495 | 31 | 1115 | 29770 |
| 8192 | 1024 | 22 | 45 | 102674 | 0 | 6 | 25 | 82207 |

At cutoff 128 the recursive mixed walker without caching was 12–20% faster than fixed. At cutoff 1024 that same walker already cost 1.47–1.57× fixed before any cache operations. The recursive K2 walker without caching cost 1.09–1.20× fixed at 128 and 1.09–1.11× at 1024. The fixed fast path omits work propagation, eligibility checks and statistics. A comparison to that path includes those differences as well as traversal, allocation and dispatch.

### Cache cost within each recursive tree

Values divide two-call time by the uncached walker for the same tree. Each column changes only the indicated read/write switches. Read-only starts empty so its probes all miss. Write-only stores results but cannot skip arithmetic. Read+write can prune hits. Effects need not add.

| Cutoff | Tree | Read-only | Write-only | Read+write |
| ---: | --- | ---: | ---: | ---: |
| 128 | K2 | 1.108 / 1.118 / 1.114 | 1.263 / 1.261 / 1.273 | 1.316 / 1.316 / 1.315 |
| 128 | Mixed | 1.059 / 1.067 / 1.066 | 1.140 / 1.136 / 1.148 | 1.148 / 1.153 / 1.162 |
| 1024 | K2 | 1.150 / 1.195 / 1.175 | 1.394 / 1.390 / 1.430 | 1.568 / 1.541 / 1.530 |
| 1024 | Mixed | 1.045 / 1.057 / 1.062 | 1.145 / 1.128 / 1.155 | 1.196 / 1.176 / 1.209 |

### Controls

These are totals for recursive mixed read+write. The two hit counts show distinct prior execution keys summed over pairs in one original pass, for the recursive exact backend and public adaptive respectively. Root repeats and uneven inputs are separate from the original aggregate.

| Cutoff | Workload | vs fixed | vs public exact mixed | Exact hits | Adaptive hits |
| ---: | --- | ---: | ---: | ---: | ---: |
| 128 | root-hit | 0.52 / 0.48 / 0.52 | 0.81 / 0.80 / 0.81 | 6 | 6 |
| 128 | 2to1 | 1.43 / 1.32 / 1.39 | 0.78 / 0.76 / 0.77 | 6 | 6 |
| 128 | 4to1 | 1.44 / 1.35 / 1.35 | 0.80 / 0.77 / 0.78 | 6 | 6 |
| 128 | no-share | 1.00 / 0.92 / 0.99 | 0.81 / 0.79 / 0.80 | 0 | 0 |
| 128 | descendant | 1.30 / 1.17 / 1.26 | 0.80 / 0.77 / 0.80 | 0 | 6 |
| 128 | original | 1.01 / 0.92 / 0.99 | 0.80 / 0.79 / 0.80 | 18 | 24 |
| 1024 | root-hit | 1.15 / 1.12 / 1.03 | 0.92 / 0.92 / 0.94 | 6 | 6 |
| 1024 | 2to1 | 1.70 / 1.66 / 1.67 | 0.95 / 0.96 / 0.96 | 3 | 3 |
| 1024 | 4to1 | 1.91 / 1.91 / 1.91 | 1.05 / 1.08 / 1.07 | 0 | 0 |
| 1024 | no-share | 1.89 / 1.88 / 1.84 | 0.89 / 0.89 / 0.90 | 0 | 0 |
| 1024 | descendant | 1.80 / 1.78 / 1.74 | 0.89 / 0.89 / 0.90 | 0 | 3 |
| 1024 | original | 1.86 / 1.84 / 1.78 | 0.89 / 0.89 / 0.90 | 9 | 12 |

Exact-only traverses the conventional arithmetic tree. In the descendant controls the desired key is present when eligible but needs an off-center split to be reached. Full adaptive finds six more keys at cutoff 128 and three more at cutoff 1024. At the high cutoff every 4:1 pair reaches the base case immediately on its shorter operand. The recursive setup cost then remains with no child product to reuse.

## Full paired results

The [pair-level CSV](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/matched/pairs.csv) includes separate tree counts, retained bytes, probe counts and median timings after each call. The table below excludes root-hit, 2to1 and 4to1. Each time in µs is the geometric mean of within-pair medians. Totals use the sum within each trial. Ratios use the geometric mean of within-pair median ratios. Prior hits count distinct Call 1 keys used in Call 2 per pair, summed for pass one. Bytes are the mean of `MemoCache.total_retained_bytes` after Call 2 in that pass. This estimates retained entry sizes and excludes interpreter memory.

`public-mixed` and `public-k2` keep all eligible reads and writes with search disabled. `public-disabled` uses the public mixed tree without caching. `public-adaptive` uses the default search. In each recursive family `primed-read` writes during Call 1 and only reads during Call 2. This control drops future admissions, so its timings are excluded from backend performance claims.

| Cutoff | Arm | Call 1 µs | Call 2 µs | Total µs | vs fixed | vs public mixed | Prior hits | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 128 | native | 6.71 / 6.72 / 6.77 | 6.34 / 6.36 / 6.38 | 13.06 / 13.08 / 13.16 | 0.04 / 0.03 / 0.04 | 0.03 / 0.03 / 0.03 | 0 | 0 |
| 128 | fixed-public | 175.93 / 196.08 / 178.41 | 164.03 / 182.56 / 168.53 | 340.81 / 379.35 / 347.57 | 1.00 / 1.00 / 1.00 | 0.80 / 0.86 / 0.81 | 0 | 0 |
| 128 | public-k2 | 383.18 / 403.93 / 378.37 | 333.71 / 349.07 / 339.77 | 719.78 / 755.43 / 720.87 | 2.11 / 1.99 / 2.07 | 1.68 / 1.71 / 1.68 | 27 | 48701 |
| 128 | public-mixed | 225.36 / 232.71 / 227.60 | 199.74 / 206.51 / 200.45 | 426.02 / 439.94 / 429.75 | 1.25 / 1.16 / 1.24 | 1.00 / 1.00 / 1.00 | 18 | 23722 |
| 128 | public-disabled | 185.15 / 193.13 / 187.85 | 177.91 / 185.00 / 179.10 | 364.02 / 378.70 / 367.46 | 1.07 / 1.00 / 1.06 | 0.85 / 0.86 / 0.86 | 0 | 0 |
| 128 | public-adaptive | 225.98 / 230.17 / 228.35 | 261.54 / 268.60 / 264.61 | 488.98 / 499.77 / 494.60 | 1.43 / 1.32 / 1.42 | 1.15 / 1.13 / 1.15 | 24 | 23583 |
| 128 | k2-none | 208.20 / 210.91 / 203.42 | 199.21 / 201.47 / 199.48 | 408.24 / 412.93 / 403.88 | 1.20 / 1.09 / 1.16 | 0.96 / 0.94 / 0.94 | 0 | 0 |
| 128 | k2-read | 230.13 / 236.30 / 226.70 | 221.81 / 224.64 / 222.62 | 452.85 / 461.92 / 449.82 | 1.33 / 1.22 / 1.30 | 1.06 / 1.05 / 1.05 | 0 | 0 |
| 128 | k2-write | 260.15 / 263.03 / 256.82 | 255.43 / 256.85 / 256.90 | 516.57 / 520.91 / 514.89 | 1.52 / 1.37 / 1.48 | 1.21 / 1.18 / 1.20 | 0 | 48701 |
| 128 | k2-read-write | 286.02 / 287.28 / 278.07 | 249.38 / 254.60 / 252.46 | 537.09 / 543.48 / 532.35 | 1.58 / 1.43 / 1.53 | 1.26 / 1.23 / 1.24 | 27 | 48701 |
| 128 | k2-primed-read | 259.09 / 263.59 / 256.77 | 203.27 / 205.77 / 205.25 | 464.12 / 471.04 / 463.69 | 1.36 / 1.24 / 1.34 | 1.09 / 1.07 / 1.08 | 27 | 25302 |
| 128 | mixed-none | 152.04 / 153.54 / 150.70 | 146.04 / 147.24 / 145.12 | 298.66 / 301.48 / 296.59 | 0.88 / 0.80 / 0.85 | 0.70 / 0.68 / 0.69 | 0 | 0 |
| 128 | mixed-read | 159.58 / 163.20 / 159.97 | 155.92 / 157.80 / 155.49 | 316.07 / 321.43 / 315.92 | 0.93 / 0.85 / 0.91 | 0.74 / 0.73 / 0.74 | 0 | 0 |
| 128 | mixed-write | 171.06 / 172.14 / 172.24 | 168.35 / 169.61 / 167.77 | 340.28 / 342.28 / 340.57 | 1.00 / 0.90 / 0.98 | 0.80 / 0.78 / 0.79 | 0 | 23722 |
| 128 | mixed-read-write | 180.78 / 183.10 / 182.53 | 160.82 / 163.06 / 160.80 | 342.78 / 347.13 / 344.52 | 1.01 / 0.92 / 0.99 | 0.80 / 0.79 / 0.80 | 18 | 23722 |
| 128 | mixed-primed-read | 172.43 / 172.93 / 171.29 | 144.93 / 146.16 / 144.54 | 318.35 / 320.26 / 316.87 | 0.93 / 0.84 / 0.91 | 0.75 / 0.73 / 0.74 | 18 | 12217 |
| 1024 | native | 6.59 / 6.58 / 6.68 | 6.33 / 6.34 / 6.43 | 12.92 / 12.93 / 13.12 | 0.41 / 0.41 / 0.39 | 0.19 / 0.20 / 0.20 | 0 | 0 |
| 1024 | fixed-public | 16.83 / 16.79 / 18.30 | 14.86 / 14.87 / 15.14 | 31.78 / 31.73 / 33.50 | 1.00 / 1.00 / 1.00 | 0.48 / 0.48 / 0.51 | 0 | 0 |
| 1024 | public-k2 | 33.72 / 33.41 / 35.70 | 30.70 / 29.87 / 30.39 | 64.98 / 63.56 / 66.34 | 2.04 / 2.00 / 1.98 | 0.97 / 0.97 / 1.00 | 15 | 18474 |
| 1024 | public-mixed | 35.03 / 34.49 / 34.51 | 31.41 / 31.19 / 31.58 | 66.57 / 65.79 / 66.24 | 2.10 / 2.08 / 1.98 | 1.00 / 1.00 / 1.00 | 9 | 10617 |
| 1024 | public-disabled | 29.11 / 29.05 / 28.83 | 26.34 / 26.42 / 26.68 | 55.58 / 55.57 / 55.61 | 1.74 / 1.75 / 1.66 | 0.83 / 0.85 / 0.84 | 0 | 0 |
| 1024 | public-adaptive | 34.70 / 33.90 / 34.85 | 53.20 / 52.21 / 52.85 | 88.63 / 86.74 / 88.44 | 2.79 / 2.73 / 2.64 | 1.33 / 1.32 / 1.33 | 12 | 10577 |
| 1024 | k2-none | 18.25 / 18.36 / 19.43 | 16.74 / 16.87 / 17.00 | 35.07 / 35.30 / 36.47 | 1.10 / 1.11 / 1.09 | 0.53 / 0.54 / 0.55 | 0 | 0 |
| 1024 | k2-read | 20.76 / 22.05 / 22.74 | 19.48 / 20.03 / 20.05 | 40.35 / 42.17 / 42.83 | 1.27 / 1.33 / 1.28 | 0.61 / 0.64 / 0.65 | 0 | 0 |
| 1024 | k2-write | 24.80 / 24.87 / 27.25 | 23.98 / 24.00 / 24.72 | 48.92 / 49.06 / 52.13 | 1.55 / 1.55 / 1.56 | 0.74 / 0.74 / 0.79 | 0 | 18474 |
| 1024 | k2-read-write | 28.84 / 27.87 / 29.41 | 25.91 / 26.34 / 26.20 | 55.01 / 54.53 / 55.81 | 1.73 / 1.72 / 1.67 | 0.83 / 0.83 / 0.84 | 15 | 18474 |
| 1024 | k2-primed-read | 24.31 / 24.88 / 27.19 | 20.11 / 20.37 / 20.78 | 44.60 / 45.39 / 48.07 | 1.40 / 1.43 / 1.44 | 0.67 / 0.69 / 0.73 | 15 | 9451 |
| 1024 | mixed-none | 25.62 / 25.81 / 25.30 | 23.74 / 23.88 / 23.87 | 49.44 / 49.69 / 49.18 | 1.56 / 1.57 / 1.47 | 0.74 / 0.75 / 0.74 | 0 | 0 |
| 1024 | mixed-read | 26.37 / 27.12 / 26.65 | 25.13 / 25.41 / 25.54 | 51.52 / 52.54 / 52.22 | 1.63 / 1.66 / 1.56 | 0.78 / 0.80 / 0.79 | 0 | 0 |
| 1024 | mixed-write | 29.00 / 28.57 / 28.98 | 27.48 / 27.44 / 27.74 | 56.50 / 56.03 / 56.77 | 1.78 / 1.77 / 1.70 | 0.85 / 0.85 / 0.86 | 0 | 10617 |
| 1024 | mixed-read-write | 30.75 / 30.39 / 31.05 | 28.13 / 27.99 / 28.34 | 58.96 / 58.45 / 59.46 | 1.86 / 1.84 / 1.78 | 0.89 / 0.89 / 0.90 | 9 | 10617 |
| 1024 | mixed-primed-read | 29.73 / 28.95 / 28.62 | 25.74 / 25.51 / 25.56 | 55.56 / 54.50 / 54.21 | 1.75 / 1.72 / 1.62 | 0.83 / 0.83 / 0.82 | 9 | 5413 |

## Receipts and checks

The research agent owned the kernel, [paired runner](../../matched_runner.py) and [first](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/matched/pass1.json.gz) and [reversed](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/matched/pass2.json.gz) runs. The integration lead owned the [control pairs](../../matched_cases.py), [retention checks](../../../tests/test_matched_retention.py) and [held-out run](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/matched/pass3.json.gz). All three measured `cb0e9099eee89d57ca8dc52edf0df12f9bfd5475`, based on `b930317`. Only output paths and JSON whitespace were normalized in the archived receipts.

Each of 16 arms ran with a fresh cache per trial. Order rotated over a seeded shuffle and reversed in pass two. Both signed results were checked outside timing. The proof replay tracks actual keys inserted on Call 1 separately from planning, newly computed Call 2 products and exact execution hits. In the JSON use `public_counts.splits` for fixed K2, `public_counts` for public adaptive variants and `matched_counts` for recursive arms. The CSV treats native as a single opaque multiplication.

Across both seed sets, two tree modes and both cutoffs, 864 calls matched the corresponding public exact engine in ordered entries, products, recomputation work, metadata, tree counts and leaf work. Replaying all 19,735 retained entries with reversed operands and a sign change produced hits. This checks the measured pairs. It does not establish long-stream performance or general recursion-depth safety.

Run in the pinned Python 3.14 environment on the measured revision. Recorded runs used CPython 3.14.10, AMD Ryzen 9 5900XT, powersave governor, affinity 4. Bash and util-linux flock serialize runs. Set CPU to an allowed core for optional taskset pinning.

```bash
set -eu
export PYTHONHASHSEED=0
run=(python)
if [[ -n ${CPU:-} ]]; then run=(taskset -c "$CPU" python); fi
args=(-m benchmarks.matched_runner --revision "$(git rev-parse HEAD)")
lock="${TMPDIR:-/tmp}/karatsuba-benchmark.lock"
flock "$lock" "${run[@]}" "${args[@]}" --seeds 17001 17002 17003 --trials 16 --output pass1.json
flock "$lock" "${run[@]}" "${args[@]}" --seeds 17001 17002 17003 --trials 16 --reverse --output pass2.json
flock "$lock" "${run[@]}" "${args[@]}" --seeds 18001 18002 18003 --trials 32 --output heldout.json
```
