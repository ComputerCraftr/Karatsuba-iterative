# Experimental planner and bounded Python cache

The [phase ledger and measurements](../benchmarks/results/phase-reconciliation/README.md)
cover historical behavior, runtime calibration, eviction, provenance and search limits.
The default Python memo cache remains unbounded. To try the measured incumbent gate
and an estimated 64 KiB cache, first generate a local profile.

```sh
python -m benchmarks.calibrate_runtime_costs ../iterative-128.json --cutoff 128
```

```python
from pathlib import Path
from karatsuba import phase4_multiply_iterative
from karatsuba.bounded_cache import BoundedMemoCache
from karatsuba.phase4_circuit import Phase4Circuit
from karatsuba.runtime_cost_model import RuntimeCostProfile

profile = RuntimeCostProfile.load(Path("../iterative-128.json"))
cache = BoundedMemoCache(
    max_bytes=65536,
    estimator=profile.price_bits,
    cutoff_bits=profile.cutoff,
    min_cache_bits=profile.floor,
)
planner = Phase4Circuit(profile)
x, y = (1 << 2048) - 1, (1 << 2047) + 3
assert phase4_multiply_iterative(-x, y, cache, planner=planner) == -x * y
```

Reuse the cache and planner across calls. The circuit periodically retries after
rejected searches. An accepted partition records a forecast. Measuring realized
savings requires a paired comparison against the incumbent. The gate bypasses
search for incompatible cutoffs or admission floors. The cache charges estimated
entry storage and does not bound process memory.

Two-level lookahead is available only in the [benchmark driver](../benchmarks/lookahead_cases.py). Its extra search cost exceeded the savings on the recorded workloads. The [phase ledger](../benchmarks/results/phase-reconciliation/README.md) separates production behavior, experimental controls and open regression work.
