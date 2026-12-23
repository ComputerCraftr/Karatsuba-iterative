# Structured multiplication experiments

All timings below are medians in microseconds on Linux x86-64, Ryzen 9 5900XT, CPU 4, powersave governor, CPython 3.14.10 and GCC 14.2.1. Runs were serialized under a common lock. These are opt-in APIs. No automatic dispatch was added to existing multiplication engines.

## Known substitution rules

The Thue–Morse test starts at symbol 1, substitutes 0 → 01 and 1 → 10, and maps the symbols to 0 and b−1. A caller already has the rule and seed. The Python controls start with a materialized operand or an equal-width random integer. Detecting structure in an opaque integer is outside this measurement.

[Seven rotating trials](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/dag.csv) and a [second pass](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/dag-repeat.csv) separate the prepared packed input and output, materialization of that output, and total time including scalar packing and rule preparation. Prepared timings include the call and returning a tuple of limbs to Python. The modular query returns the scalar product modulo 65,537 and the exact digit length. It never constructs the expanded word.

| Base | Word bits | Scalar bits | Prepared | With output | Total | Python * | Random * | Modular |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|2|4,096|4,096|29.30|32.38|43.85|8.62|8.53|19.68|
|2|65,536|65,536|524.09|579.93|641.84|732.32|734.56|43.01|
|2|524,288|524,288|4867.43|5183.36|5607.99|20184.52|20233.40|202.98|
|2|524,288|128|589.52|785.79|801.95|38.93|39.03|24.78|
|10|108,853|108,853|816.83|6851.03|11490.25|1661.75|1651.16|67.61|

The equal-width binary case first won among these samples at 65,536 bits. At 524,288 bits the two total-time speedups were 3.60× and 3.58×. The [original scalar conversion](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/dag-original.csv) took the total to 1.61 seconds by repeatedly dividing a large integer. The new binary boundary streams bits through 31-bit limbs. Short scalars lost, and decimal output conversion erased the prepared advantage. The [ternary opaque block run](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/morphism-final.json) also lost at depth 12. A 128-bit scalar took 1,010 µs for block output and 1,316 µs with conversion versus 1.80 µs for Python. The block API first converts its input to an integer. Its explicit 16-digit packing uses the Python DAG path. See also the [earlier run](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/morphism.json).

Each layer starts with scalar times coded digit. The exact join places children by suffix length in MSB-first order, traversing from the right to accumulate the offsets. A shift by k digits uses a limb offset of floor(k/m) and a residual multiplier b^(k mod m). Only two symbol layers are live. For the modular path, each child supplies a residue, length and reduced base power so the parent can concatenate without expanding digits. Literal tests include erasures, leading zeroes, coded Rudin–Shapiro, Fibonacci, a three-symbol Pisot substitution and nonuniform Sturmian examples.

## Runtime radix

[Final samples](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/radix.csv) use seven trials, independent signed pair checks and positive cold comparisons. The cutoff is 12 packed limbs. The binary C++ control uses 12 times the limb width in bits. Python radix recursion uses the packed base itself. Cold inputs match across all bases and widths. The native aligned columns include tuple marshaling and return packed output. Full K includes Python packing and integer reconstruction. Decimal packing uses B = 10⁹ or 10¹⁸.

| Bits | Limb bits | Python * | Binary K | Aligned K | Toom-3 | Adaptive | Full K |
|---:|---:|---:|---:|---:|---:|---:|---:|
|4,096|32|8.72|16.77|44.67|85.33|166.60|188.49|
|4,096|64|8.78|9.14|25.14|32.62|36.77|206.19|
|16,384|32|80.09|129.10|360.25|521.15|1205.98|2084.48|
|16,384|64|80.68|56.87|173.16|199.63|275.31|2588.64|

The wider arithmetic helps prepared decimal operands here. Conversion costs dominate the full path. [Earlier timings](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/radix-original.csv) used repeated slicing. The final kernel compares cached operands directly with endpoint ranges. All 77 priming pairs produced one prior execution hit and one shifted decision. Call 1 creates a 12-limb low block in a 36-limb product. Call 2 changes both roots, swaps signs and reuses the block in a 30-limb product. Pair sizes are in limbs, so their bit counts vary across representations. The cache search is heuristic, bounded by entry count and scoped to one representation. It can be expensive on misses.

For B = b^m below 2^32 or 2^64 the schoolbook step is at most (B−1)² + 2(B−1) = B²−1 including output and carry. Unsigned 64-bit arithmetic covers the portable kernel. Wide mode needs unsigned 128-bit products and division. The native build rejects an unsupported explicit wide request. Binary engine behavior is unchanged.

## Sorted digits

For distinct positive digits d_j, let Δ_j be the gap from the preceding digit, starting at zero, and e_j the number of digits at least d_j. The numerator is Σ Δ_j b^e_j − d_max. Multiplying two numerators includes both constants and combines equal powers before exact division by (b−1)². Multiplication by a signed scalar uses just one divisor of b−1. The modular query reduces the numerator modulo q times the divisor first, so q may share factors with the divisor.

[Sixteen decimal pairs per length](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/sorted.csv) start with positive digits 1 through 9 in varying runs. At 18,432 digits, sparse convolution took 56.94 µs, modular output 129.37 µs and integer materialization including convolution 26,610 µs. Python multiplication on existing integers took 669.38 µs. Converting both words and then multiplying took 2,741 µs. Keep sparse results only when the consumer can use them.

The reuse diagnostic samples a complete depth-five Karatsuba tree with 364 nodes per product, including descendants of hits. Only exact pairs seen in previous products count. The 18,432-digit inputs produced 28 matches out of 5,824 binary nodes and 736 out of 5,824 for both base 10 and 10⁹. These decimal lengths have identical aligned split boundaries in both forms. Node matches are potential reuse, not saved runtime.

## Factor products and verification

[Forward](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/factors.csv), [reverse](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/reversed.csv) and [final reverse](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/factors-final.csv) runs use seven rotations each. These are odd 32-bit inputs with no primality assumption. The single native call schedules CPython integer multiplication. Checked packed leaves use unsigned 32-bit or 64-bit accumulators. Larger factors remain exact. The weighted arm uses a bit-length heap.

| Count | math.prod | Balanced | Weighted | Packed 32 | Packed 64 |
|---:|---:|---:|---:|---:|---:|
|16|1.12|1.33|4.12|2.41|1.81|
|128|15.36|13.93|39.66|20.05|15.15|
|512|163.51|96.93|203.98|118.07|99.97|
|4,096|8269.51|2299.96|3274.42|2450.61|2310.10|
|16,384|132784.42|20753.28|24931.97|21135.37|20549.24|

The first sampled balanced win was 128 factors. At 4,096 factors the forward and final reverse speedups were 3.60× and 3.61×. Even with a warm exact bucket, 4,096 repeated small factors took 854 µs versus 118 µs balanced in the forward pass. Counting and canonicalizing inputs cost more than the saved work. No measured advantage supports promoting the bucket or weighted modes.

The historical [C++ comparison](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/libraries.csv) at `852af8a` used default Boost `cpp_int`. For that configuration, build the benchmark from that revision. The current small-factor benchmark labels its explicitly sized inline storage as `boost-inline256`. Its results must be kept separate from the published `boost` rows.

The [C++ comparison](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/structured/libraries.csv) uses the same uniform multiset in generation order, with prepared operands, vector copying and intermediate allocation. Python arms shuffle the same multiset. At 4,096 factors, the separate C++ limb tree took 2,185 µs, Boost 780 µs, GMP 537 µs and FLINT 384 µs. These are separate arithmetic interfaces. The wheel has no GMP or FLINT dependency.

Verification checks supplied products, including composites and duplicates. After sign and zero handling, the total valuation e2 includes powers of two in even composites. Remaining odd nonunits of widths w_i and multiplicities e_i require bit length between 1 + e2 + Σ e_i(w_i−1) and e2 + Σ e_i w_i. Pure powers of two get a separate exact check. Native bounds guard division and saturate before overflow. A mismatch modulo 2^64 can reject a candidate. Acceptance requires exact equality. At 4,096 factors the final pass took 3,075 µs for a valid tree, 393 µs for a bit-envelope rejection, 445 µs for a low-residue rejection and 3,085 µs for a same-width, same-residue mismatch. No factor discovery or primality tests are performed.

## Reproduce

The first DAG wheel was built around cf7d1a4 with the original conversion. The original timing drivers were recorded at a09e11c. The first optimized wheel used 7e2d145, with the radix driver added at 89127c5. Final radix and repeat measurements used bd6544a. The exact compiler, interpreter, CPU and governor above describe one machine. No other operating system was timed.

Use Bash, an external Python 3.14 virtual environment and a fresh absolute OUT directory. Select an allowed logical CPU. The comparison executable needs C++20, Boost headers, GMP, FLINT and pthreads. The recorded libraries were GMP 6.3.0 and FLINT 3.4.0. Keep the Python assertions enabled.

```bash
set -eu
root=$PWD
mkdir -p "${OUT:?}"
KARATSUBA_REQUIRE_NATIVE=1 python -m pip install .
c++ -std=c++20 -O2 -I. benchmarks/factor_libs.cpp -o "$OUT/factor_libs" -lflint -lgmp -lpthread
cd "$OUT"
exec 9>"${TMPDIR:-/tmp}/karatsuba-benchmark.lock"
flock 9
export PYTHONHASHSEED=0
taskset -c "${CPU:?}" ./factor_libs 7 > libraries.csv
taskset -c "$CPU" python "$root/benchmarks/sorted_products.py" > sorted.csv
taskset -c "$CPU" python "$root/benchmarks/packed_dag.py" > dag.csv
taskset -c "$CPU" python "$root/benchmarks/packed_dag.py" > dag-repeat.csv
taskset -c "$CPU" python "$root/benchmarks/morphism_bench.py" --depth 12 --trials 10 --output morphism-final.json
taskset -c "$CPU" python "$root/benchmarks/factor_products.py" --trials 7 > factors.csv
taskset -c "$CPU" python "$root/benchmarks/factor_products.py" --trials 7 --reverse > factors-final.csv
taskset -c "$CPU" python "$root/benchmarks/radix_products.py" > radix.csv
```
