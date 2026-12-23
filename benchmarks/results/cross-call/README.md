# Reuse across two distinct calls

See [timings and reuse counts](#results) for the two measured passes.

## What the fixture measures

The [signed nonroot audit](../../release_audit.py) seeds a chosen product before timing. The [two-call fixture](../../cross_call.py) starts empty and times both multiplications. Call 1 multiplies a negative operand by a positive one. Call 2 uses different operands with the corresponding blocks swapped and the negative sign on the second operand. Its root key must be absent after Call 1.

The proof run records admitted keys separately from timings. A Call 2 execution hit counts only when the exact canonical magnitude pair was stored during Call 1. Planner probes and hits on new Call 2 entries earn no credit. The target is the requested block itself. Reusing a smaller product inside that region does not prove that the target was cached.

| Operand bits | Low Toom block | High Toom block | Low half | Interior quarter |
| ---: | ---: | ---: | ---: | ---: |
| 2048 | 688 | 672 | 1024 | 512 |
| 4096 | 1376 | 1344 | 2048 | 1024 |

Widths are in bits. High blocks start at twice the low Toom width and interior blocks start a quarter of the way from the low end. The independent control copies no bits. The low half contains a full low Toom block, so a smaller hit there is possible even when the half itself was never multiplied.

At cutoff 128 the default admission floor is 256 bits. At cutoff 1024 it is 768 bits. With 2048-bit inputs and the higher cutoff, Call 1 computes the outer Toom products but both fall below the floor. An interior quarter can instead be absent because Call 1 never multiplied those particular operands.

## Results

**Keep the current defaults and fixed Karatsuba.** No policy with verified cross-call reuse matched fixed Karatsuba on total time at either cutoff. Even within individual size and workload groups with hits, none came within 5% of fixed in both passes. Native multiplication was fastest.

The fixed handoff improved overall time by about 6% versus current adaptive. It preserved the low half but lost Toom block reuse. At cutoff 128 it reused a first-call key in 6 of 30 cases, down from 18. At cutoff 1024 it reused one in 6 of 30, down from 9. Its inexpensive limb-product estimates for cache work can affect the second planner decision.

Shallow admission recovered the smaller Toom blocks at cutoff 1024, doubling cases with reuse from 9 to 18. It also took 38% more total time than current adaptive. Suppressing both reads and writes saved about a quarter of the time at that cutoff but removed all cross-call reuse.

Each time is the geometric mean of the 30 per-case medians in microseconds. Totals use the sum within each trial before taking the median. Ratios divide total time by the indicated comparator. Pairs show the first and reversed-order passes. The last two columns count cases with any verified execution reuse and with the exact target reused, respectively. Both passes agreed on those counts.

| Cutoff | Engine | Call 1 µs | Call 2 µs | Total µs | vs fixed | vs adaptive | Any | Target |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 128 | native | 5.41 / 5.45 | 5.35 / 5.34 | 10.76 / 10.79 | 0.04 / 0.04 | 0.03 / 0.03 | 0 | 0 |
| 128 | fixed | 144.86 / 149.36 | 135.25 / 138.98 | 280.78 / 288.85 | 1.00 / 1.00 | 0.73 / 0.74 | 0 | 0 |
| 128 | adaptive | 181.48 / 183.82 | 202.00 / 203.67 | 384.40 / 388.21 | 1.37 / 1.34 | 1.00 / 1.00 | 18 | 12 |
| 128 | loop-default | 226.20 / 227.77 | 244.88 / 245.40 | 472.88 / 473.75 | 1.68 / 1.64 | 1.23 / 1.22 | 18 | 12 |
| 128 | shallow | 207.31 / 208.82 | 221.37 / 220.98 | 429.61 / 430.37 | 1.53 / 1.49 | 1.12 / 1.11 | 18 | 12 |
| 128 | read-only | 211.60 / 210.59 | 205.68 / 206.18 | 417.93 / 417.15 | 1.49 / 1.44 | 1.09 / 1.07 | 0 | 0 |
| 128 | write-only | 220.11 / 219.79 | 216.93 / 217.24 | 437.17 / 437.66 | 1.56 / 1.52 | 1.14 / 1.13 | 0 | 0 |
| 128 | write-then-read | 218.44 / 220.27 | 230.68 / 230.57 | 450.51 / 451.43 | 1.60 / 1.56 | 1.17 / 1.16 | 18 | 12 |
| 128 | neither | 202.51 / 201.73 | 197.39 / 197.69 | 400.88 / 400.02 | 1.43 / 1.38 | 1.04 / 1.03 | 0 | 0 |
| 128 | lean-handoff | 156.01 / 160.63 | 200.68 / 201.86 | 357.38 / 363.18 | 1.27 / 1.26 | 0.93 / 0.94 | 6 | 6 |
| 1024 | native | 5.34 / 5.37 | 5.29 / 5.32 | 10.63 / 10.69 | 0.41 / 0.42 | 0.15 / 0.15 | 0 | 0 |
| 1024 | fixed | 14.04 / 14.01 | 11.60 / 11.62 | 25.71 / 25.73 | 1.00 / 1.00 | 0.37 / 0.37 | 0 | 0 |
| 1024 | adaptive | 28.60 / 28.38 | 40.85 / 41.10 | 69.83 / 69.91 | 2.72 / 2.72 | 1.00 / 1.00 | 9 | 6 |
| 1024 | loop-default | 31.15 / 31.55 | 43.79 / 44.19 | 75.27 / 76.01 | 2.93 / 2.95 | 1.08 / 1.09 | 9 | 6 |
| 1024 | shallow | 34.98 / 35.41 | 61.48 / 61.16 | 96.51 / 96.81 | 3.75 / 3.76 | 1.38 / 1.38 | 18 | 12 |
| 1024 | read-only | 29.28 / 28.64 | 27.16 / 26.97 | 56.52 / 55.69 | 2.20 / 2.16 | 0.81 / 0.80 | 0 | 0 |
| 1024 | write-only | 30.26 / 29.85 | 28.79 / 28.60 | 59.10 / 58.57 | 2.30 / 2.28 | 0.85 / 0.84 | 0 | 0 |
| 1024 | write-then-read | 29.48 / 30.02 | 41.66 / 41.70 | 71.51 / 72.08 | 2.78 / 2.80 | 1.02 / 1.03 | 9 | 6 |
| 1024 | neither | 27.16 / 27.10 | 25.57 / 25.58 | 52.83 / 52.75 | 2.05 / 2.05 | 0.76 / 0.75 | 0 | 0 |
| 1024 | lean-handoff | 19.35 / 19.40 | 46.82 / 46.40 | 66.28 / 65.90 | 2.58 / 2.56 | 0.95 / 0.94 | 6 | 6 |

## Policy definitions and limitations

The [policy driver](../../cross_call_policies.py) calls the public engines for native, fixed and adaptive comparisons. Its experimental stack carries depth and copies scheduled frames. Compare isolated cache effects against `loop-default`, which includes this overhead and ran 8–23% slower than public adaptive. The policy times describe the prototypes as implemented.

- `shallow` admits only the root and immediate children for execution lookups and writes, even below the usual floor. Split scoring retains the regular planner floor.
- `read-only` makes probes but never primes the empty cache. `write-only` stores products without reading them. `neither` disables both.
- `write-then-read` stores without reading on Call 1 and reads without storing on Call 2.
- `lean-handoff` splits once at the midpoint, uses fixed Karatsuba for three child products and stores them and the root. Call 2 uses public adaptive multiplication.

The receipt field `target_state` describes the production adaptive tree. An unrestricted cold replay checks its split counts against normal admission before identifying computed keys. The per-policy fields `first_keys`, `execution_hits`, `plan_hits` and `target_written_by_policy` describe actual observed keys. These checks cover the specified fixtures. Equal split counts alone would not establish identical trees for arbitrary data.

## Receipts and reproduction

[Pass 1](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/cross-call/pass1.json.gz) and [pass 2](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/cross-call/pass2.json.gz) contain 600 rows each. Only output paths were normalized. Each trial used a fresh cache shared by the two calls. Timings exclude cache construction, checks and instrumentation. Policies ran in a seeded shuffle, reversed in the second pass. Each combination of input size, cutoff, block and seed used 15 trials per policy.

The research agent measured `de46d0221bfbf7f8e3ecdbdb40f5b9ee5109b021` using the original dependencies at `89d04f5`. The tooling agent validated new pins separately at `3a10dc0`. The integration lead checked every recorded hit against first-call keys and verified each trial total. The measured environment used CPython 3.14.10, AMD Ryzen 9 5900XT, powersave governor, affinity 4 and hash seed zero.

To repeat, use the benchmark revision in a separate checkout with its development requirements. Run the two commands serially in Bash with no other benchmark active. The example uses flock from util-linux and supports optional taskset affinity via CPU.

```bash
export PYTHONHASHSEED=0
run=(python)
if [[ -n ${CPU:-} ]]; then run=(taskset -c "$CPU" python); fi
args=(-m benchmarks.cross_call_policies --revision "$(git rev-parse HEAD)" --seeds 12501 12502 12503 --trials 15)
lock="${TMPDIR:-/tmp}/karatsuba-benchmark.lock"
flock "$lock" "${run[@]}" "${args[@]}" --output final-pass1.json
flock "$lock" "${run[@]}" "${args[@]}" --reverse --output final-pass2.json
```
