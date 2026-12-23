# Cache work, retained results and prepared calls

Use the direct scalar loop for unrelated one-limb inputs and consider views for repeated long products. Keep admission settings workload-specific. A floor can discard useful hits even when it saves time on misses. All new policies are opt-in. No fixed engine was removed.

These results use installed Linux x86-64 wheels, CPython 3.14.10, GCC 14.2.1, 64-bit limbs, Ryzen 9 5900XT, CPU 4, powersave governor and a serial benchmark lock. The current runtime is `d4ada416f2837c2d71f47f81345a4effff527257`. The benchmark scripts through `725e335` include the independent-session check. The previous runtime is `bd6544a`, unchanged through `852af8a`. All products were checked against Python integers.

## What a hit costs

The table gives median nanoseconds per operation over nine trials. The [handle fixture](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/cache-work/handles.csv.gz) measures prepared signed inputs. Copy and view compare the actual operand magnitudes. Identity authenticates two live Python objects and uses their serials as a commutative key. Intern includes both full input keys. First measures the first handle product. Output measures explicit integer conversion of identity hits. The [work fixture](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/cache-work/work.csv.gz) supplies the final three columns, each a single prepared call on a fresh session. Direct disables caching and enables the scalar loop, which applies only to one-limb factors. W1024 uses a minimum of 1,024 limb pairs.

| Limb counts | Copy | View | Identity | Intern | First | Output | Cold default | Cold direct | Cold W1024 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 × 1 | 338 | 296 | 340 | 13234 | 4809 | 258 | 691 | 551 | 571 |
| 2 × 2 | 329 | 289 | 339 | 12223 | 4629 | 263 | 671 | 551 | 521 |
| 4 × 4 | 337 | 278 | 335 | 12103 | 4749 | 279 | 682 | 551 | 571 |
| 8 × 8 | 340 | 279 | 333 | 11932 | 4569 | 306 | 721 | 621 | 611 |
| 16 × 16 | 371 | 282 | 333 | 12012 | 4789 | 387 | 931 | 751 | 822 |
| 32 × 32 | 333 | 282 | 335 | 12604 | 8736 | 561 | 3276 | 2995 | 3086 |
| 1 × 512 | 446 | 350 | 347 | 13575 | 4909 | 2429 | 1422 | 1152 | 1242 |
| 2 × 512 | 436 | 340 | 339 | 12894 | 5160 | 2362 | 1884 | 1533 | 1613 |
| 4 × 512 | 433 | 340 | 337 | 12544 | 5841 | 2451 | 2404 | 2204 | 2265 |
| 8 × 512 | 437 | 341 | 334 | 12574 | 7163 | 2462 | 3727 | 3526 | 3667 |
| 16 × 512 | 439 | 341 | 338 | 12674 | 9658 | 2488 | 6382 | 6251 | 6282 |
| 32 × 512 | 447 | 344 | 336 | 13335 | 23253 | 2894 | 19908 | 19186 | 19757 |
| 1 × 2048 | 3463 | 624 | 390 | 23745 | 6131 | 12250 | 2965 | 2134 | 2826 |
| 32 × 2048 | 2969 | 627 | 395 | 23804 | 125166 | 14931 | 74690 | 72206 | 74330 |

The 1 × 2,048 identity hit took 390 ns and integer conversion added 12,250 ns. A workflow that needs an integer after every step pays that conversion repeatedly. Short balanced inputs often favored the value view. The identity path has Python dictionary and owner-check overhead. These are Python public calls returning native storage, including wrapper allocation where applicable. They do not isolate a C++ pointer access.

The two fixtures have different allocation histories. For 1 × 512, the work fixture measured 2,243 ns for a prepared warm copy and 375 ns for a view. The handle fixture measured 446 and 350 ns. Both retain returned objects through timing. Absolute copy times were sensitive to allocation order. Avoid treating either ratio as a general speedup.

## Admission and provenance

The old root exemption is real. With `min_admit_limbs=4` the previous and current default policies admitted 1 × 512 and reused the signed, swapped root. The work fixture recorded 64 prior root hits, 64 probes, zero writes and 8,208 resident bytes on a warm trial. Both `gate_root_limbs=True` with a four-limb minimum and `min_work=1024` eliminated all those hits, probes and writes. At 2 × 512 the work threshold still admits the pair. A work floor alone also admits 1 × 2,048. A short-operand floor distinguishes that case.

For 1 × 512 unrelated inputs, default prepared calls took 3,452 ns, disabling the cache took 2,460 ns and enabling direct scalar arithmetic with caching disabled took 2,354 ns. Starting full, default ran 64 probes, 64 writes, 64 evictions and zero root hits from 16 unrelated entries. The final payload was 131,328 bytes. Below-floor and disabled-cache arms that admitted no preload are empty controls. Inspect the `initial` column before interpreting saturation. Native FIFO capacity here is separate from the unbounded Python MemoCache.

The work fixture rotates arms and reverses alternate trials. Warm trials prime by multiplying the opposite sign in swapped order. Cold uses one pair, no-share uses distinct inputs from an empty session, and saturated attempts 16 unrelated preloads. Warm-int includes input and output conversion. Batches use 64 operations or 24 for 2,048-limb inputs. Counters are deltas across timed calls only. The view path skips duplicate lookups on a miss and charges pinned cache allocations after eviction. These root measurements do not count as evidence for descendant reuse.

## Prepared substitutions

For 65,536 binary digits, each family pools four cases over nine trials. Vary-rules fixes the multiplier at 65,537 and changes the two substitution rules. Vary-scalar fixes the rules and varies four primes. Intern checks the whole descriptor, including the signed multiplier. Resolve authenticates a token. Import transfers packed digits into a native value. Chain multiplies that handle by an already interned −31 and hits a primed result. Initial inclusive time ends after integer output and excludes the independent oracle.

| Family | Intern µs | First resolution µs | Import µs | Inclusive µs | Re-intern µs | Resolve ns | Import hit ns | Chain ns | Chain output µs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Vary rules | 23.15 | 337.69 | 29.54 | 396.96 | 7.64 | 349 | 577 | 369 | 4.45 |
| Vary scalar | 23.21 | 341.73 | 29.96 | 401.13 | 7.76 | 347 | 574 | 367 | 4.40 |

Resolving an existing descriptor avoids rebuilding it. Computing a new descriptor for a scalar product is expensive when the full operand is already available. The descriptor and native handle sessions have independent caps. Their counters cover retained payloads, including pinned objects. They exclude working memory and indexing overhead.

## Canonical factor buckets

[Seven alternating paired trials](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/cache-work/buckets-final.json.gz) compare exact multiplicity buckets to the installed balanced product API. The ratio is median bucket time divided by median balanced time. Reusing a warm bucket with no floor cost 2.48× at 8,192 factors, 1.21× at 32,768, 0.98× at 49,152 and 0.84× at 65,536. At 65,536 factors the 400,000-bit floor admitted a 462,581-bit bucket. The ratios were 0.84× warm, 0.85× permuted, 1.79× cold and 1.82× saturated. A saturated miss evicted one entry from a full two-entry cache. The four counter deltas are hits, misses, bypasses and evictions.

At 49,152 factors the same floor bypassed a 346,486-bit bucket but still paid grouping and powering costs, taking 1.93× balanced time. Use the ordinary product API for small or unrelated batches. This sample brackets a warm crossover for one distribution and gives no universal threshold.

## Previous and current wheels

The first comparison ran previous then current, followed by current then previous, with matching trial seeds and the same three common modes. Raw samples are available for [previous 1](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/cache-work/previous1.csv.gz), [current 1](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/cache-work/current1.csv.gz), [current 2](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/cache-work/current2.csv.gz) and [previous 2](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/cache-work/previous2.csv.gz). Cold geometric mean ratios across shapes moved from 1.07× to 0.89×. Single-call timing and whole-process order confound this comparison. In particular the second previous pass had unusually slow small calls.

The [batched follow-up](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/cache-work/paired.csv.gz) uses 16 paired trials. Each timed call has a distinct context, empty or primed exactly once by a signed swap. The process order alternates every trial. Each batch contains 128 balanced calls or 32 long-operand calls. Every warm operation recorded an exact root hit and no cold operation did. For each shape take the median of the 16 paired current/previous elapsed ratios. Their geometric mean over 18 shapes was **0.985× cold and 0.949× warm**. The largest shape medians were 1.033× cold at 8 × 512 and 1.034× warm at 4 × 2,048. The 1 × 1 medians were 0.926× and 0.921×. These small changes are specific to prepared roots on this machine. No floor was enabled for this comparison.

## Reproduce

Use Bash on Linux, an external virtual environment with Python 3.14 and wheel build tools, a C++20 compiler, util-linux tools, an allowed CPU and an empty caller-selected output directory. Start at the repository root. Keep assertions enabled. The two wheels have the same distribution version, so install each into its own target. The previous and current source archives can be built without switching branches.

```bash
set -eu
ROOT=$PWD
: "${OUT:?choose a fresh absolute output directory}"
: "${CPU:?select an allowed CPU}"
mkdir -p "$OUT"
export PYTHONHASHSEED=0
for arm in previous current; do
  rev=bd6544a
  if [ "$arm" = current ]; then rev=d4ada41; fi
  mkdir "$OUT/$arm-src"
  git archive "$rev" | tar -x -C "$OUT/$arm-src"
  KARATSUBA_REQUIRE_NATIVE=1 python -m pip install --no-deps --target "$OUT/$arm" "$OUT/$arm-src"
done
cd "$OUT"
exec 9>"${TMPDIR:-/tmp}/karatsuba-benchmark.lock"
flock 9
for pass in 1 2; do
  arms="previous current"
  if [ "$pass" = 2 ]; then arms="current previous"; fi
  for arm in $arms; do
    PYTHONPATH="$OUT/$arm" taskset -c "$CPU" python "$ROOT/benchmarks/work_floor.py" --baseline >"$arm$pass.csv"
  done
done
export PYTHONPATH="$OUT/current"
taskset -c "$CPU" python "$ROOT/benchmarks/work_floor.py" >work.csv
taskset -c "$CPU" python "$ROOT/benchmarks/handle_economics.py" >handles.csv
taskset -c "$CPU" python "$ROOT/benchmarks/bucket_floor.py" --runs 7 --output buckets-final.json
echo 'wheel,trial,a,b,warm,count,ns,root_hits' >paired.csv
for trial in {0..15}; do
  arms="previous current"
  if ((trial % 2)); then arms="current previous"; fi
  for arm in $arms; do
    PYTHONPATH="$OUT/$arm" taskset -c "$CPU" python "$ROOT/benchmarks/paired_roots.py" "$arm" "$trial" >>paired.csv
  done
done
```

For CSV fixtures divide each time by its row count before taking medians. The work and handle fixture seeds are `131071 * trial + 4096 * short + long`. Factor inputs use seed 241. The paired check also shuffles shape order with the trial number. Timing excludes setup unless explicitly listed. Use the installed public entry points outside the checkout to avoid importing source modules in place of wheel binaries.
