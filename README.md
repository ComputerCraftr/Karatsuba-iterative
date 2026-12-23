# Karatsuba-iterative

A C++20 core and Python wheel for multiplying large signed integers. Use a stateless
call for independent products, a session to reuse operands and partial products,
or a structured operation when you already know how the digits or factors were built.
The wheel exposes Python APIs. The C++ headers are internal to the build.

For small independent products, start with Python’s `*`. In the [native measurements](benchmarks/results/native/README.md),
explicit Karatsuba took 43 µs for a 16,384-bit pair including conversions, versus
81 µs for Python. At 128 bits Python was faster. GMP and FLINT led the prepared
library comparisons. Measure your workload with its actual conversion costs.
Timing and memory access depend on operand values. Avoid secret inputs.

## Install

Use Python 3.14. From a checkout, install the package into your active environment.
A native source build needs CPython development headers and a C++20 compiler.
GMP, FLINT and Boost are optional benchmark dependencies.

```sh
python -m pip install .
python -I -c "from karatsuba.native import Session; print(Session().stats().get('limb_bits', 'pure Python'))"
```

To require the extension or deliberately build the pure wheel, choose one of
these shell commands in a fresh environment.

```sh
KARATSUBA_REQUIRE_NATIVE=1 python -m pip install .
KARATSUBA_PURE=1 python -m pip install .
```

Run examples outside the checkout so local sources cannot shadow the installed
wheel. The pure implementation of `karatsuba.native` uses Python integer arithmetic
and returns empty session statistics. The Python split planners work in either build.

## Multiply once

```python
from karatsuba.native import multiply

x, y = (1 << 8192) - 1, 3 - (1 << 4096)
assert multiply(x, y) == x * y
assert multiply(x, y, algorithm="karatsuba", bits=32) == x * y
```

The default algorithm is `adaptive`. Explicit alternatives are `schoolbook`,
`karatsuba`, `toom3` and experimental `toom4`. The stateless call keeps no cache.
Native binary arithmetic uses 64-bit limbs when double-width arithmetic is
available and falls back to 32-bit limbs on other targets. The default arithmetic
cutoff is 1,024 bits, with a minimum effective size of one limb.

## Keep operands and products in a session

```python
from karatsuba.native import Session

session = Session(capacity=256, max_bytes=1 << 20, floor=256)
x, y = (1 << 4096) + 7, -(1 << 2048) + 1
left, right = session.pack(x), session.pack(y)
first = session.product(left, right)
view = session.product_view(right, left)
assert int(first) == int(view) == x * y
session.freeze()
assert session.multiply(-y, x) == -x * y
session.clear()
assert int(view) == x * y
```

`pack` creates a session-owned `BigInt`. Use `product` to keep results packed and
`int(value)` at the Python boundary. Both arguments must come from the same
session. On a hit `product_view` can borrow immutable storage after full operand
comparison. A miss returns an owned value. Freezing keeps reads and stops writes.
Clearing drops the table and counters while preserving policy. Python calls hold the GIL.

The native FIFO defaults to 256 entries and 8 MiB of operand and product limbs.
In `stats()`, add `retained_bytes` and `pinned_bytes` once to count live cache
storage, including evicted allocations still held by views. The cap excludes
caller-owned packed inputs and copies, indexes, allocator overhead and scratch space.

- `split="AdaptiveMask"` considers cached widths at eligible nodes. `ExactOnly` checks conventional splits and `Fixed` uses Karatsuba.
- `admission` supports `Always`, `DepthCapped` with inclusive `max_depth`, `SecondMiss` and `ReadOnly`. Approximate miss history affects admission only. Every value hit requires full equality.
- Both descendant operands must meet `floor` bits and `min_admit_limbs`. Roots normally bypass those thresholds. `gate_root_limbs=True` applies the limb floor there too. `min_work` gates both probes and writes at every depth by the product of operand limb counts. See the [work-floor measurements](benchmarks/results/cache-work/README.md).

## Reuse an interned handle

For a chain of operations, intern each signed input once. The following example also imports a substitution product without converting the expanded value to a Python integer.

```python
from karatsuba.descriptors import DescriptorSession
from karatsuba.handles import HandleSession
from karatsuba.morphism import Morphism

rules = Morphism(2, {0: (0, 1), 1: (1, 0)})
plans = DescriptorSession(capacity=8, max_bytes=1 << 20)
token = plans.intern(rules, (1,), 12, -19)
values = HandleSession(descriptors=plans, max_bytes=1 << 20)
word = values.from_descriptor(token)
scale = values.intern(23)
result = values.product(word, scale)
assert values.product(scale, word) is result
assert int(result) == -19 * 23 * rules.evaluate((1,), 12).value
```

Interning compares full values or prepared descriptions. Later calls authenticate the original token or value by owner and identity. Each session has its own retained payload budget, including externally pinned results. Descriptor accounting charges Python tuples and integers conservatively, even for repeated references. Handle accounting includes packed storage and integer keys. These limits exclude metadata, allocator overhead and temporary computation. Insufficient space raises `MemoryError`. Clear invalidates inputs for reuse while existing results remain convertible. Freeze disallows new admissions. Previously interned descriptors can still resolve lazily. The pure wheel uses Python integers for arithmetic.

## Use structure you already know


These opt-in modules use the same wheel. The original binary multiplication APIs remain independent.

```python
from karatsuba.factors import product, verify_factorization
from karatsuba.morphism import Morphism
from karatsuba.packed_dag import prepare
from karatsuba.radix import PackedSession, RadixSession
from karatsuba.sorted_words import SortedWord

decimal = PackedSession(10)
assert decimal.multiply(-123, 456) == -56088
assert RadixSession(7).multiply(144, 99) == 14256

rules = Morphism(2, {0: (0, 1), 1: (1, 0)})
packed = prepare(rules, (0,), -7).run(3)
assert packed.length == 8 and int(packed) == -7 * 0b01101001
assert rules.multiply_scalar((0,), 3, -7, modulus=97).value == int(packed) % 97

a = SortedWord.from_counts(10, {0: 2, 1: 2, 9: 1})
b = SortedWord.from_digits(10, [2, 2, 5])
assert int(a.product(b)) == 119 * 225
assert a.scale(-7).modulo(81) == -833 % 81

assert product([2, -3, 3, 6]) == -108
assert verify_factorization(-108, [(-3, 3), (4, 1)])
```

- `RadixSession` accepts any integer base of at least two. Its Python cutoff is in radix digits with a minimum of eight. `PackedSession` uses a cutoff in packed limbs, with a native minimum of two. `pack`, `multiply_packed` and `unpack` in `karatsuba.radix` use little-endian magnitude tuples. A session fixes the representation. The default 32-bit packing gives nine decimal digits per limb. Explicit 64-bit packing gives eighteen on native targets with double-width arithmetic. Use the Python API for a radix too large for a limb.
- `Morphism` accepts a most-significant-first seed. Optional `coding` maps symbols to output digits. Missing replacements preserve symbols and empty replacements erase them. `prepare` binds a scalar and rule table for reuse. `run` returns a signed packed product with the original expanded digit length. Native exact lengths must fit `size_t`. Use `multiply_scalar(..., modulus=q)` for large modular queries. `BlockMultiplier` separately caches opaque input blocks per scalar and radix context.
- `SortedWord` validates nondecreasing digits or accepts a sparse histogram with positive counts. Its product and scalar methods keep the result sparse until `int` or `modulo` is requested.
- `product` defaults to a balanced tree. Try `strategy="weighted"` or `strategy="packed"` with `pack_bits=32` or `64`. `karatsuba.buckets.FactorBuckets` caches small-factor multisets across batches. `verify_factorization` checks exact equality of supplied integer powers with nonnegative exponents. It accepts composite bases. It neither discovers factors nor certifies primality.

See the [structured comparisons](benchmarks/results/structured/README.md) for conversion costs and workload-specific results.

## Inspect Python split decisions


```python
from karatsuba import HybridMultiplicationStats, MemoCache, adaptive_multiply_iterative

cache = MemoCache(cutoff_bits=128)
a, b = (1 << 511) + 3, (1 << 511) + 7
adaptive_multiply_iterative(a, b, cache)

x, y = (1 << 1023) + a, (1 << 1023) + b
stats = HybridMultiplicationStats()
assert adaptive_multiply_iterative(x, y, cache, stats) == x * y
assert stats.split_counts[2, 512] == 1
assert adaptive_multiply_iterative(-y, x, cache) == -(x * y)
```

Both `adaptive_multiply_iterative` and `adaptive_multiply_recursive` accept the
same cache. At each eligible node the chooser checks exact low and high products
before changing a conventional Karatsuba or Toom-3 split. Width hints alone
cannot produce a hit. Reversed and signed operands share magnitude keys.

`MemoCache` grows until you discard entries or call `clear_entries()`. The default
descendant admission floor is twice the arithmetic cutoff, capped at 768 bits.
Root lookups remain eligible. For an explicit storage budget, see
[BoundedMemoCache](docs/experiments.md). It charges estimated Python storage
and promotes execution hits only. In the [64 KiB trials](benchmarks/results/phase-reconciliation/README.md#read-cost-and-cache-pressure-at-64-kib),
weighting protected more repeats during working-set turnover. FIFO was faster
on scan pollution and mixed reuse. The FIFO comparison for Python is a benchmark control.

## Further reading

- [Development and verification](docs/development.md)
- [Migration from the original planners](docs/migration.md)
- [Benchmark summaries and reproduction](benchmarks/results/README.md)
- [Calibration, cache trade-offs and remaining work](benchmarks/results/phase-reconciliation/README.md)
