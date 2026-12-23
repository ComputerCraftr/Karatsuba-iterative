# Native wheel measurements

The fastest tested native mode for large dense inputs was usually explicit Karatsuba. Keep the native API opt-in. A useful descendant hit did not guarantee a faster pair, and the prepared library comparisons favor GMP and FLINT. The Python defaults, fixed paths and caller-owned caches remain unchanged.

## Installed wheel

Medians in microseconds, including integer conversion and result allocation. These balanced rows pool two seeds, eight rotated trials and two passes at cutoff 1,024. Native columns use 64-bit limbs except SB32. SB denotes schoolbook and K denotes Karatsuba. Python fixed and recursive columns use the existing iterative Karatsuba and recursive adaptive APIs respectively.

| Bits | Python * | Python fixed | Python recursive | SB32 | SB64 | K | Toom-3 | Toom-4 | Adaptive |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|128|0.19|0.60|1.63|0.67|0.66|0.65|0.65|0.71|0.70|
|1,025|1.01|4.49|11.03|1.48|1.20|1.52|2.18|3.17|2.33|
|4,096|8.64|23.92|54.13|9.44|4.57|5.97|11.80|16.43|12.17|
|16,384|80.55|204.18|302.77|119.36|48.45|43.22|78.81|129.86|78.97|
|32,768|243.68|576.32|1234.05|461.36|181.54|121.48|287.08|257.76|288.42|
|65,536|742.55|1712.56|2391.23|1829.25|694.70|357.58|547.62|968.46|549.48|
|131,072|2240.43|5073.95|7343.00|7302.06|2738.65|1056.76|1879.34|1899.67|1881.12|
|262,144|6804.91|15232.60|30057.38|29294.25|11080.43|3193.42|6412.58|7031.27|6400.98|

Toom-4 beat Toom-3 at 32,768 bits but lost again at 65,536 and above. No sustained crossover justified automatic selection. Modes can use simpler child splits when the requested arity leaves a top chunk empty. Moving from 32 to 64 bits roughly quarters the schoolbook limb-pair count on large balanced products. At 65,536 bits the measured schoolbook ratio was 2.63×. For radix B the inner step is bounded by (B−1)² + 2(B−1) = B²−1 including the existing limb and carry. The implementation requires a double-width accumulator.

## Two calls with different signed roots

Median total microseconds per pair, including both calls but excluding fixture and session creation. The Call 2 column is a separate median for the integer session. Both native session arms use 64-bit limbs, 256 slots and a 1,024-bit admission floor. Packed includes both conversions. Stateless uses the adaptive arithmetic with no cache. Inputs are 12,288 bits on the long side except for the 18,401-bit descendant case.

| Cutoff | Case | Session | Call 2 | Packed | Stateless | Python fixed | Python recursive | Python * |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
|128|Low|366.2|166.9|367.2|365.8|2529.9|2486.6|100.5|
|128|Descendant|759.2|361.5|759.3|720.1|7356.9|4548.4|202.8|
|128|4:1|118.7|51.5|120.9|121.2|452.7|639.2|43.2|
|128|Saturated|413.7|208.3|415.6|366.0|2532.2|2792.3|100.7|
|1024|Low|130.1|62.8|132.5|125.7|234.2|700.1|100.3|
|1024|Descendant|200.6|102.4|200.9|181.5|585.1|910.4|208.2|
|1024|4:1|28.1|13.1|31.3|29.2|69.3|114.3|42.9|
|1024|Saturated|151.4|76.7|153.9|125.0|234.8|795.1|100.1|
|1024|No share|142.5|74.7|144.6|125.8|233.7|783.6|100.5|

At 16,384 × 4,096 bits cold, native adaptive took 138.1 and 24.5 µs at cutoffs 128 and 1,024. Native K took 132.5 and 23.7 µs. The small paired 4:1 gains above do not establish cold parity.

The [fixture](../../native_cases.py) moves the first call's upper 2,017-bit pair into a second-call child with a conventional 1,920-bit split. The [installed tests](../../../tests/test_native.py) verify admission by replaying the first call and querying that exact pair. A separate two-call run gets one prior descendant hit with mask search and none with exact-only search. All measured paired arms with counters had zero root hits. Subtract Call 1 counters from Call 2 for execution hits, probes and evictions. The unrelated saturation setup fills all slots before timing, so prior hits in that arm can also refer to fixture entries.

At cutoff 1,024, floors 0, 256, 1,024 and 2,048 yielded descendant pair medians of 235.6, 234.0, 200.6 and 199.7 µs. Median retained limb bytes were 161,708, 161,708, 99,848 and 84,832. The highest floor lost both the descendant and 4:1 reuse. At cutoff 128, a zero floor also lost the low-block hit through churn. No universal floor follows from these runs.

At 65,536 bits with floor and cutoff 1,024, packing both operands took 9.90 µs, the first packed product 563.46 µs and unpacking 10.32 µs. The exact integer repeat took 18.96 µs and is excluded above. For eight distinct partners sharing one operand the [batch](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/native/batch.json.gz) medians were 5,045 µs packed, 5,026 µs integer session, 4,453 µs stateless and 5,927 µs Python. The opaque API allows boundary control but showed no reliable batch advantage.

## C++ comparisons

Dense prepared operands, median nanoseconds over eight rotations, cutoff 1,024. The native cold arm reuses scratch without memo entries. Frozen timings use one worker after priming with a related input. Two simultaneous workers also verify correctness on shared immutable entries. Pinning to one CPU precludes parallel scaling conclusions.

| Bits | Native cold | Frozen | Boost | GMP | FLINT |
|---:|---:|---:|---:|---:|---:|
|256|50|60|50|30|30|
|4,096|8842|9488|2936|1282|1278|
|16,384|68394|62632|27171|11020|10936|
|65,536|488158|553320|248848|80837|79965|
|131,072|1700692|2085842|753186|206483|205271|
|262,144|5902653|7596232|2265404|536258|530362|

The [CSV](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/native/libraries.csv) includes sparse, repeating, delta and fixed-operand controls. Library conversion arms include importing input limbs and multiplying with reusable destinations. FLINT imports via GMP. They exclude result export and Python overhead. At 65,536 bits these medians were 251,488 ns for Boost, 80,502 for GMP and 80,431 for FLINT. Whole-library results do not establish a benefit for an embedded GMP leaf. No external arithmetic library is linked into the wheel.

## Reproduction

Linux x86-64, Ryzen 9 5900XT, CPU 4, powersave governor, CPython 3.14.10, GCC 14.2.1, GMP 6.3.0 and FLINT 3.4.0. Wheel runs used 2a3a718, batch driver 6dcaef9 and library driver 72458cf. The later cleanup removed an unused helper. See [first](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/native/1-1024.json.gz) and [reversed](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/native/2-1024.json.gz) passes and the shorter cutoff-128 [first](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/native/1-128.json.gz) and [reversed](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/native/2-128.json.gz) passes. Each compressed wheel receipt includes its argument vector, revision, interpreter and raw samples. The lower cutoff sweep stops at 16,384 bits for independent inputs.

Use a fresh Python 3.14 environment outside the checkout, development headers, C++20 and a Bash shell on Linux. Set CPU to an allowed logical CPU and OUT to a fresh absolute output directory outside the checkout. The library comparison additionally needs Boost headers, GMP and FLINT development packages, pkg-config and a compiler with unsigned 128-bit arithmetic. Use a common lock across runs.

```bash
set -eu
root=$PWD
rev=$(git rev-parse HEAD)
mkdir -p "${OUT:?}"
KARATSUBA_REQUIRE_NATIVE=1 python -m pip install .
c++ -std=c++20 -O3 -I. -DKARATSUBA_BENCH_GMP -DKARATSUBA_BENCH_FLINT \
  benchmarks/native_libs.cpp $(pkg-config --cflags --libs flint) -pthread -o "$OUT/native_libs"
cd "$OUT"
export PYTHONHASHSEED=0
exec 9>"${TMPDIR:-/tmp}/karatsuba-benchmark.lock"
flock 9
for pass in 1 2; do
  flags=()
  if [ "$pass" = 2 ]; then flags=(--reverse); fi
  for cutoff in 1024 128; do
    sizes=()
    if [ "$cutoff" = 128 ]; then sizes=(--sizes 128 129 256 512 1024 1025 2048 4096 8192 16384); fi
    taskset -c "${CPU:?}" python "$root/benchmarks/native_wheel.py" --revision "$rev" \
      --output "$pass-$cutoff.json" --cutoff "$cutoff" --max-fixed-bits 262144 \
      --trials 8 --seeds 17001 17002 --floors 0 256 1024 2048 "${sizes[@]}" "${flags[@]}"
  done
done
taskset -c "$CPU" python "$root/benchmarks/native_batch.py" --revision "$rev" --output batch.json
for size in 256 4096 16384 65536 131072 262144; do
  taskset -c "$CPU" ./native_libs "$size" 8 > "flint-$size.csv"
done
```
