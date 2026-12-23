# Phase reconciliation and release evidence

The historical patch contains a useful optimization. In the four-product case at cutoff 16, the calibrated gate recovered all four cached products in eight of eight trials. It took **2.66 ms** versus 65.41 ms for the current iterative incumbent. At higher cutoffs the same gate missed opportunities. Keep calibration and weighted eviction opt-in. The normal planner still uses structural work, and ordinary Python `MemoCache` remains unbounded.

## What survived each phase

| Phase | Verified, retained or recovered | Superseded, deferred or next |
|---|---|---|
| 1 · `64caa9e` | Signed and swapped roots, nonnegative keys, independent midpoint leaf accounting, iterative and recursive parity. [Memo regressions](../../../tests/test_historical_memo.py) | The old memo multiplier duplicated supported paths. A cached entry records its original tree's work. It cannot tell us the time a different tree would have taken. |
| 2 · `6cef521` | The shared one-level chooser checks exact low and high pairs at each eligible node. [Split regressions](../../../tests/test_historical_splits.py) retain a small exhaustive frozen-cache K2 oracle. | The old full-search planner stays retired. At seed 42 with Toom disabled, the 1,536/512 LSB and MSB cases select the 768-bit midpoint. The old off-center pruning advantage is not guaranteed. |
| 2.5 · `a174d0f` | Planner invocation, eligible node, bypass and probe bounds, plus unchanged K2 selection as the Toom threshold rises. | Recent width hints are sampled at call entry unless supplied. Full per-node cache scans and old quality fields stay retired. |
| 3 · `52c24c0` | Signed Toom evaluation, zero cancellation, K2 fallback and hybrid selection. The [matched-tree test](../../../tests/test_runtime_cost_model.py) reproduces 15 K2 versus 25 mixed leaves at 4,096 bits, cutoff 1,024, seed 17001. It checks both calls against the public exact-only path using empty hints. | See [matched controls](../matched/README.md) for why exact-only timing includes tree choice. The legacy hybrid planner and duplicate interpolation engine stay retired. |
| 4 · `f76f271` | Sparse beam search, disjoint ranges, signed assembly and rejection tests. Scoring and execution now deduplicate nonzero value pairs. Bounded-cache misses retain work even when admission fails. Wide operands with few candidate values use exact aligned byte search, with mask fallback. | No duplicate recursive block engine. The structural planner can miss profitable skewed residuals. |
| 4.5.4 · Mac patch | Independent profile per backend and cutoff, pricing of actual K2/Toom children including eligible repeated siblings, full elapsed-time acceptance check, isolated warm and replay views. | No historical constants loaded into current production. The forecast uses a measured grid and first-level reuse, so it can miss deeper reuse. Further work should reduce rejected-search cost. |
| 5 | [BoundedMemoCache](../../../karatsuba/bounded_cache.py) adds explicit estimated-byte, size and work limits. Only execution hits promote. The bounded victim sample uses estimated nanoseconds times decayed frequency divided by charged bytes. | Weighted policy loses to FIFO at higher floors. Keep explicit policy selection. No claim of an RSS limit or exact Python allocator accounting. |
| 6 | [Isolated two-level experiment](../../lookahead.py), small oracle and refresh checks. | No production hook. Extra search lost time and no measured sibling refresh cleared its cost. Native lookahead remains deferred. |
| 7 | [Opt-in provenance graph](../../../karatsuba/provenance.py) validates supplied factors, exact divisions and powers. It groups shared factors such as P² in (PQ)(PR) and bounds graph size, payload and intermediate widths. Existing handles, morphisms and sorted-word paths remain independent. | Opaque inputs are never factored. Integration with native handles is deferred. The conservative bit guard can reject some fitting products. |
| 8 | [Phase4Circuit](../../../karatsuba/phase4_circuit.py) tracks attempts, accepted partitions and bypasses. After two failures it skips 16 similarly sized requests before retrying. Cache replacement, clearing or explicit reset restarts learning. | This tracks failed searches, not observed counterfactual wins. No online optimizer. A changed hot set can wait until the next retry. |
| 9 | The profiled planner rejects above 16,384 bits, 4,096 entries, 8 MiB of estimated payload or 256 discovered cross-pairs. Beam width 4, 16 retained hits and 64 cells per partition bound scoring. Tests cover dense postings, wrong profiles, elapsed budget, collisions, byte limits and replay isolation. | Deadline checks are cooperative. A single operation can overrun, and a late plan is rejected. The unprofiled path retains its existing cache scan. These routines have data-dependent timing. |

The clean break at `9368ca6` removed the duplicate engines. The Mac checkout was based on `f76f271`, 135 commits behind `6097f3c` with zero divergent committed changes. Its 183,577-byte patch covered 30 files. SHA-256 was `f33a337f08e2a10c647359d7a768c8b3f4c6552523b4c09af2aca2278f03c6d2`. It passed `git apply --check` in a temporary export of the original revision. All 84 donor tests passed there. The checkout and patch were left intact.

## Comparable timings

Linux x86-64, Ryzen 9 5900XT, CPU 4, powersave governor, CPython 3.14.10. Serial runs used a common lock. These are Linux reruns of the historical code. The original Darwin timings were not pooled. Each arm got independent identical warm entries and call-entry hints. Setup and output checks were excluded. Each shape used one warm-up and eight trials with rotating, reversing arm order. The public API verified exact products and signed swaps. CSV `prior` counts execution hits on preloaded keys before the swap check. Revisions ran in separate processes. Compare arms within each process first.

Historical patch (`mac-final.csv`) with fresh schema 2 profile (`runtime-cost-profile.json`) at cutoff 16 measured 182.91 ms iterative and 9.22 ms calibrated on the four-product input. The central two-hit fixture measured 4.06 and 4.36 ms. Its CSV `structural` arm denotes the historical default reference model. Pre-port main (`baseline-final.csv`) at `6097f3c` missed all four keys at cutoff 16. The current measurements (`current-final.csv`) use `c6c88de`. Median times below are microseconds.

| Case | Cutoff | Iterative | Recursive | Structural | Calibrated 5% | Calibrated 20% |
|---|---:|---:|---:|---:|---:|---:|
| Four 7,680-bit products | 16 | 65,408 | 55,081 | 67,702 | 2,660 | 2,691 |
| Four 7,680-bit products | 128 | 2,563 | 2,089 | 305 | 2,742 | 370 |
| Four 7,680-bit products | 1,024 | 362 | 339 | 219 | 366 | 475 |
| Central 256-bit blocks | 16 | 1,723 | 1,376 | 1,847 | 1,812 | 1,926 |
| Central 256-bit blocks | 128 | 78 | 66 | 183 | 83 | 82 |
| Central 256-bit blocks | 1,024 | 20.5 | 20.3 | 125.9 | 24.1 | 24.7 |
| Four 512-bit products | 16 | 1,274 | 1,010 | 149 | 1,346 | 202 |

The four-product inputs have 256-bit edges on either side of two 7,680-bit blocks per operand. The 5% budget is the historical policy. The challenger must also save more than 10% and 5 µs after elapsed planning. The 20% arm tests more search time. Neither setting won everywhere. Calibration is explicit and requires a matching engine, cutoff and cache floor. The gate prices the actual incumbent split with nonmutating probes, then runs normal adaptive fallback on rejection. Forced partitions and exact roots bypass selection.

Snapshot and circuit controls (`controls.csv`) at `9844947` fixed the same partition outside timing. Both views suppress writes and copy metadata. Replay exposes planning keys but forces execution misses. At cutoff 16 the four hits took 2.49 ms versus 96.07 ms for replay. At 128 the figures were 173 and 6,150 µs. At 1,024 they were 77 and 447 µs. These are execution-only comparisons. On the central fixture the circuit bypassed 36 of 40 searches at every cutoff. Median totals at cutoff 1,024 fell from 22.6 to 20.0 µs.

## Cache turnover and memory

Runs use seed 17001 and seven rotated trials. Each trial makes four passes over 16 random 1,024-bit pairs, then four over a disjoint set. With a 65,536-byte charge cap, the initial policy (`initial-128.csv.gz`) at `d79bd85` aged entries too rapidly and recorded zero execution hits. The revised sample includes both newcomers and older entries. Previously hot entries age on new admissions. Probationary entries get longer to establish reuse. At most eight entries per tier are scored per eviction.

Cutoff 128 samples (`turnover-128.csv.gz`) show median per-call time across trial totals and repeat root hits per 48 opportunities. A and B are successive working sets.

| Policy | A µs | B µs | A hits | B hits |
|---|---:|---:|---:|---:|
| Weighted, 256-bit floor | 43.99 | 47.61 | 45 | 45 |
| FIFO, 256-bit floor | 96.27 | 95.20 | 0 | 0 |
| Weighted, 512-bit floor | 17.23 | 19.53 | 48 | 48 |
| FIFO, 512-bit floor | 15.63 | 15.77 | 48 | 48 |
| Unbounded, 256-bit floor | 21.66 | 21.58 | 48 | 48 |

At cutoff 1,024 (`turnover-1024.csv.gz`) the default 768-bit floor already exceeds 512, so both floor arms coincide. All policies retained all repeats. Weighted A/B times were 2.99/4.60 µs, FIFO 1.65/1.55 and unbounded 1.36/1.17. The weighting overhead dominates cheap roots.

Python `charged_bytes` uses integer digit counts, representative entry and tuple sizes and a 2,048-byte policy allowance per entry. This constant-time estimate peaked at 65,448 bytes in the weighted 128 run. Inherited `total_retained_bytes` is a different payload estimate. Both exclude caller-owned evicted entries. Native [FIFO storage](../../../native/bridge.hpp) already enforces `max_bytes` against exact limb-array bytes, including evicted allocations held by borrowed views. Add `retained_bytes` and `pinned_bytes` once. Index, wrapper, allocator and scratch costs are external. Native eviction does not use saved-time weighting.

## Remaining experiments

The 128 (`lookahead-128.csv`) and 1,024 (`lookahead-1024.csv`) lookahead runs used independently calibrated recursive prices. Across four widths and eight alternating trials, summed times were 1.70× and 2.17× baseline for cold and warm-low at cutoff 128. At cutoff 1,024 they were 2.17× and 3.43×. The selector runs only inside a single-threaded benchmark scope.

Provenance measurements (`provenance.json`) at 8,192 bits gave medians of 277 µs to form and evaluate the graph, 114 µs for a prepared evaluation and 137 µs for direct recomputation. At 2,048 bits the prepared graph took 14.65 µs versus 14.07 µs direct. These are nine fixed-order samples with a repeated identity, so they do not justify implicit dispatch.

## Read cost and cache pressure at 64 KiB

[Read and stream driver](../../cache_reads.py) compared `9844947` and `e33467b` in
before/after/after/before order. Each pass rotated and reversed the arms over
nine trials. Each warmed read trial used the same eight signed 1,024-bit roots
for 4,096 lookups. Each stream trial started from a fresh cache. The reported
medians cover 18 trials per version. The base arm binds the inherited
`MemoCache.get` to a populated weighted cache.

| Read operation | Median ns per hit |
|---|---:|
| Base lookup and execution counters | 398 |
| Add a second canonical pair | 503 |
| Also update the frequency dictionary and run power decay | 803 |
| Also maintain the protected order | 1,028 |
| Force a promotion and demotion on every hit | 1,265 |
| Actual weighted method before | 1,323 |
| Actual weighted method after | 693 |
| Same-floor FIFO after | 401 |

Intermediate rows are cumulative operation mirrors. The churn case imposes
four protected slots. Neither the mirrors nor differences of medians isolate
individual CPU instructions. The optimized method checks full operand equality
once, then uses the live entry identity for policy metadata. A protected hit
within the same admission epoch increments frequency without power decay.
Discard, clear and reconstruction maintain that index.

| Stream and floor | FIFO ms | Weighted before / after ms | FIFO / weighted root hits | Descendant hits each | Peak charged bytes FIFO / weighted |
|---|---:|---:|---:|---:|---:|
| Scan, 768 | 0.705 | 2.063 / 1.904 | 6 / 5 | 0 | 63,360 / 63,360 |
| Mixed, 256 | 6.878 | 12.057 / 11.294 | 72 / 72 | 36 | 64,640 / 64,276 |
| Mixed, 512 | 4.683 | 5.839 / 5.578 | 72 / 72 | 0 | 63,360 / 63,360 |

Scan used cutoff 1,024, six roots warmed twice before timing and four one-shot
products following each of 36 hot requests. Both policies lost the hot set
under sustained pressure. The mixed stream used cutoff 128 and 36 four-call
groups starting empty. A signed first call was followed by a different swapped
pair sharing its low 352-bit blocks, then both roots repeated. A separate replay
verified absence before call one, retained the exact entry written by that call
and checked its execution count after call two. Neither planning probes nor
new call-two entries received credit. At floor 256 both had 36 additional plan
hits. Raising the floor removed all 36 admissions and saved time. At the low
floor final charges were 64,640 and 64,260 bytes, with payload estimates of
7,615 and 7,266 bytes. The new method preserved all measured hit and eviction
counts. Weighted eviction remains opt-in.

The updated A/B run retained 45/48 roots in each low-floor group, taking
43.53/47.32 µs per call versus 96.72/95.73 for FIFO with zero repeat hits.
At floor 512 both retained 48/48 and FIFO won again. At cutoff 1,024 weighted
took 2.70/4.18 µs versus 1.61/1.54 for FIFO. The low-floor turnover result
does not generalize to scan resistance.

## Reproduction

Use the repository development environment and run serially. The published
tables use local measurements. File names in this report identify external
receipts. Refitting is necessary for another machine. Choose an empty output
directory outside the checkout. Use the same allowed core and governor
throughout each comparison if pinning is available.

```sh
export PYTHONHASHSEED=0
out=$(mktemp -d)
mkdir "$out/profiles" "$out/before"
for engine in iterative recursive; do
  for cutoff in 16 128 1024; do
    python -m benchmarks.calibrate_runtime_costs "$out/profiles/$engine-$cutoff.json" \
      --engine "$engine" --cutoff "$cutoff"
  done
done
python -m benchmarks.phase_reconciliation current "$out/profiles" > "$out/current.csv"
python -m benchmarks.phase4_controls "$out/profiles" > "$out/controls.csv"
for n in 128 1024; do
  python -m benchmarks.lookahead_cases --profile "$out/profiles/recursive-$n.json" \
    --output "$out/lookahead-$n.csv"
  python -m benchmarks.bounded_cache --profile "$out/profiles/iterative-$n.json" \
    > "$out/turnover-$n.csv"
done
python -m benchmarks.provenance --rounds 9 --output "$out/provenance.json"
git archive 9844947 karatsuba | tar -x -C "$out/before"
for run in before-1 after-1 after-2 before-2; do
  path="$PWD"
  case "$run" in before-*) path="$out/before:$PWD" ;; esac
  PYTHONPATH="$path" python -P -m benchmarks.cache_reads "$out/profiles" > "$out/reads-$run.csv"
done
```

For historical replay export `6097f3c` and `f76f271` separately with
`git archive`. Only in the latter temporary export, verify the supplied patch
digest above, run `git apply --check` and apply it, then run
`python -m benchmarks.calibrate_runtime_costs`. From the current root run
`PYTHONPATH="$export_dir" python -P benchmarks/phase_reconciliation.py "$version" "$export_dir"`
with `baseline` and `mac` respectively. The private donor patch is required
for the latter. Native profiles require a matching installed native build for
each of `native64` and `native32`, with forced 32-bit compilation for the latter
on this host. Run the calibrator from a directory where the intended wheel is
imported and check the limb width before collecting samples.

## Frozen reference and stream coverage

The conventional reference is `baseline-conventional` at
`e68601ecd4c97118d8356a7c0eec607c5765bd2f`, the direct parent of Phase 1
memoization. Its exported iterative and recursive implementations passed 25
historical tests. Pin the full commit for reproducibility. An annotated tag
alone cannot enforce remote immutability.

The [stream matrix](../../stream_matrix.py) at `ab8ff54` exercised the unchanged
`f97c887` kernels. A–D retain the existing generators. E–J name the specific
extensions used here. The last three columns give median execution hits for
Python iterative at cutoff 128. A hit on a root counts once.

| Case | Input relationship | Fresh | Primed | Stream |
|---|---|---:|---:|---:|
| A | Independent random, unrelated priming | 0 | 0 | 0 |
| B | Repeated pair | 0 | 12 | 11 |
| C | One repeated operand | 0 | 0 | 0 |
| D | Shared low half | 0 | 12 | 11 |
| E | Shared high 1,376 bits | 0 | 12 | 11 |
| F | Shared interior at offset 1,280 | 0 | 0 | 0 |
| G | Use each previous product as a new operand | 0 | 12 | 0 |
| H | Pool of three frequently reused low blocks | 0 | 12 | 9 |
| I | Replace all three hot blocks halfway through | 0 | 9 | 6 |
| J | Common known factor, opaque integer API | 0 | 0 | 0 |

Fresh starts empty per call. Primed executes each case's seed calls outside
timing and retains subsequent writes. Stream starts empty once per case.
G's primed hits are the producer roots. Passing the resulting integer onward
gave no automatic reuse. J primes the common square without exposing a factor
graph. F does not invoke the separate interior planner. The matrix covers the four stated adaptive engines only. It does not benchmark every algorithm on every case.

The table below gives median summed public-call milliseconds across 132
calls per trial, alternating signed operand order. Each case used 12 pairs
except G with 24 calls. Seeds 17001–17003 ran twice each, rotating and
reversing mode order. Sessions and checks were outside timing. The engines
ran serially, so these totals describe the workload mix and cannot establish
small cross-engine differences.

| Engine | Cutoff | Fresh ms | Primed ms | Stream ms | Peak observed bytes |
|---|---:|---:|---:|---:|---:|
| Iterative | 128 | 38.99 | 40.46 | 43.01 | 363,552 |
| Recursive | 128 | 30.55 | 33.29 | 35.43 | 363,552 |
| Native 64 | 128 | 5.29 | 4.54 | 4.59 | 84,656 |
| Native 32 | 128 | 4.55 | 4.30 | 4.36 | 99,156 |
| Iterative | 1,024 | 7.03 | 10.63 | 11.32 | 117,000 |
| Recursive | 1,024 | 6.47 | 9.93 | 10.75 | 117,000 |
| Native 64 | 1,024 | 1.66 | 2.00 | 2.06 | 108,976 |
| Native 32 | 1,024 | 2.21 | 2.53 | 2.60 | 107,248 |

An independent replay sampled storage at call boundaries. Python sums
`sys.getsizeof` once per reachable table, key, entry and distinct integer
identity, including shared integer objects. Native counts retained and pinned
limb bytes. Neither measures peak process memory or allocator fragmentation.
Python used unbounded caches with floors 256 and 768. Native used 256 entries,
8 MiB and floor 256. Rows include the SHA-256 of the corresponding original
engine/cutoff profile and use its settings. No measured price was substituted
into production dispatch. Both installed native wheels used the Windows
portability source revision `b0f8426` built on Linux with GCC, including a
separate forced-32 build.

## Observed yield versus accepted plans

[Benchmark-only controller](../../yield_breaker.py) at `7f4b526` compares
matched 20% planner budgets on independent immutable snapshots. Both arms
skip four calls after two losses and retry. Each fixture has a fresh bucket.
One arm accepts the planner decision as success. The other credits measured
kernel prices only for actual execution hits following an accepted plan.
Credit must exceed the larger of elapsed planning time and the measured probe
price times the number of planning peeks. This is a modeled saving on
observed hits. Only the separately timed control tests the wall-time claim.

| Four-product case at cutoff 128 | Search off | Acceptance | Execution yield |
|---|---:|---:|---:|
| Warm, median ms per 12 calls | 32.32 | 5.25 | 5.14 |
| Replay forcing execution misses, median ms | 31.46 | 73.48 | 45.65 |
| Warm execution hits across six trials | 0 | 288 | 288 |
| Replay planning peeks across six trials | 0 | 2,376 | 792 |

On the smaller four-product replay at cutoff 16 the same comparison gave
14.97, 21.94 and 17.22 ms. Search still lost to bypass on replay. The
central warm fixture produced no accepted plans and took 0.97, 1.00 and
1.00 ms. Keep this control outside production. The live experiment below tests ordinary eviction and recovery after a losing interval.

Run `python -m benchmarks.stream_matrix "$out/profiles/$engine-$cutoff.json"`
for each backend and cutoff above, redirecting stdout to an external CSV.
For native runs use the matching installed wheel first on the import path,
followed by the checkout for benchmark sources. The driver rejects mismatched
limb widths. Run `python -m benchmarks.yield_breaker "$out/profiles"` once
with the iterative 16 and 128 profiles. The new receipts are in the external
`stream-f97c887` archive with a checksum manifest.

## Live eviction and recovery

The [live benchmark](../../live_yield.py) at `ceac1d0` kept one writable 64 KiB
FIFO and one breaker window per trial. Every arm started empty. Six hot
requests preceded an unrelated scan and eight requests with a new hot set.
Each hot request computed four producer pairs through the adaptive API before
using the products as interior blocks of a distinct signed root. Timings include
producers, consumers and policy bookkeeping. The scan used 25 small or nine
large roots, enough to verify that every original hot key was gone. No cache
reset, manual insertion or forced miss occurred. Each cutoff used a freshly
calibrated iterative profile with the indicated experimental admission floor.

Median total milliseconds over eight rotated and reversed trials with four
paired seeds, using the same 20% planning budget as the snapshot experiment.

| Cutoff / floor in bits | Search off | Always search | Acceptance breaker | Yield breaker |
|---|---:|---:|---:|---:|
| 16 / 512 | 41.51 | 40.56 | 39.19 | 39.34 |
| 128 / 7,680 | 68.60 | 100.71 | 99.28 | 89.07 |

At floor 512 the yield breaker recovered by request two in all eight trials,
executing 220 of 256 possible prior block hits during recovery. It beat
bypass eight times and acceptance twice. At floor 7,680 it beat acceptance
eight times and bypass zero times. Both breakers missed all 256 recovery
opportunities despite four live keys at each retry. Writes during execution
can evict a planned key before its lookup. Always searching captured all 256
but paid more to replenish and retain the blocks. Recovery counts require
the same entry object present before the consumer to register an execution hit.

**Keep both adaptive breaker experiments opt-in.** The new yield rule had
no consistent advantage over the best simpler alternative. Production dispatch
is unchanged. Further lookahead, graph integration and broader tuning remain
deferred pending evidence of a net benefit.

From the repository root, choose an external output directory as above and run
each pair serially. The external `live-ddcf0e7` archive contains the profiles,
per-call samples, summary script and SHA-256 manifest.

```sh
export PYTHONHASHSEED=0
for pair in 16-512 128-7680; do
  python -m benchmarks.calibrate_runtime_costs "$out/$pair.json" \
    --cutoff "${pair%-*}" --floor "${pair#*-}"
  python -m benchmarks.live_yield "$out/$pair.json" > "$out/$pair.csv"
done
```
