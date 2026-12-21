# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Fixed and cache-aware integer multiplication."""

from karatsuba.adaptive_multiply import adaptive_multiply_iterative
from karatsuba.adaptive_recursive import adaptive_multiply_recursive
from karatsuba.baseline import (
    DEFAULT_CUTOFF_BITS,
    KaratsubaStats,
    integer_digits_base_n,
    karatsuba_multiply_iterative,
    karatsuba_multiply_recursive,
    karatsuba_split_inputs,
    number_base,
    number_base_bit_shift,
)
from karatsuba.block_convolution import (
    BlockSpec,
    execute_block_convolution,
    partition_operand,
    slice_limbs,
)
from karatsuba.hybrid_stats import HybridMultiplicationStats
from karatsuba.memo_cache import MemoCache, MemoEntry, canonical_pair
from karatsuba.multiply_cost import estimate_cold_work_from_bits, karatsuba_cold_work
from karatsuba.phase4_multiply import phase4_multiply_iterative
from karatsuba.phase4_planner import BlockConvolutionPlan, Phase4Planner
from karatsuba.phase4_stats import Phase4MultiplicationStats
from karatsuba.planner import PlannerCacheSynopsis
from karatsuba.subrange_index import SubrangeIndex
from karatsuba.toom3 import is_toom3_eligible, toom3_multiply_iterative, toom3_multiply_recursive

__all__ = [
    "DEFAULT_CUTOFF_BITS",
    "BlockConvolutionPlan",
    "BlockSpec",
    "HybridMultiplicationStats",
    "KaratsubaStats",
    "MemoCache",
    "MemoEntry",
    "Phase4MultiplicationStats",
    "Phase4Planner",
    "PlannerCacheSynopsis",
    "SubrangeIndex",
    "adaptive_multiply_iterative",
    "adaptive_multiply_recursive",
    "canonical_pair",
    "estimate_cold_work_from_bits",
    "execute_block_convolution",
    "integer_digits_base_n",
    "is_toom3_eligible",
    "karatsuba_cold_work",
    "karatsuba_multiply_iterative",
    "karatsuba_multiply_recursive",
    "karatsuba_split_inputs",
    "number_base",
    "number_base_bit_shift",
    "partition_operand",
    "phase4_multiply_iterative",
    "slice_limbs",
    "toom3_multiply_iterative",
    "toom3_multiply_recursive",
]
