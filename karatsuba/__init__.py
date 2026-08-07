"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Karatsuba multiplication package re-exporting baseline and adaptive algorithms.
"""

from karatsuba.adaptive_karatsuba import (
    adaptive_karatsuba_multiply_iterative,
    adaptive_karatsuba_multiply_recursive,
)
from karatsuba.baseline import (
    DEFAULT_CUTOFF_BITS,
    KaratsubaStats,
    integer_digits_base_n,
    karatsuba_multiply_iterative,
    karatsuba_multiply_recursive,
    karatsuba_split_inputs,
    karatsuba_split_inputs_shift_subtract,
    number_base,
    number_base_bit_shift,
    schoolbook_multiply,
)
from karatsuba.karatsuba_plan import KaratsubaPlan
from karatsuba.memo_cache import MemoCache, MemoEntry, canonical_pair
from karatsuba.memo_karatsuba import (
    memo_karatsuba_multiply_iterative,
    memo_karatsuba_multiply_recursive,
)
from karatsuba.multiply_cost import (
    StructuralCostModel,
    estimate_cold_work_from_bits,
    karatsuba_cold_work,
)
from karatsuba.planner import (
    PLANNER_MIN_BITS,
    OneLevelPlanner,
    PlannerCacheSynopsis,
    PlanningMode,
    plausible_splits,
)
from karatsuba.planner_oracle import StaticCacheExhaustiveOracle

__all__ = [
    "DEFAULT_CUTOFF_BITS",
    "PLANNER_MIN_BITS",
    "KaratsubaPlan",
    "KaratsubaStats",
    "MemoCache",
    "MemoEntry",
    "OneLevelPlanner",
    "PlannerCacheSynopsis",
    "PlanningMode",
    "StaticCacheExhaustiveOracle",
    "StructuralCostModel",
    "adaptive_karatsuba_multiply_iterative",
    "adaptive_karatsuba_multiply_recursive",
    "canonical_pair",
    "estimate_cold_work_from_bits",
    "integer_digits_base_n",
    "karatsuba_cold_work",
    "karatsuba_multiply_iterative",
    "karatsuba_multiply_recursive",
    "karatsuba_split_inputs",
    "karatsuba_split_inputs_shift_subtract",
    "memo_karatsuba_multiply_iterative",
    "memo_karatsuba_multiply_recursive",
    "number_base",
    "number_base_bit_shift",
    "plausible_splits",
    "schoolbook_multiply",
]
