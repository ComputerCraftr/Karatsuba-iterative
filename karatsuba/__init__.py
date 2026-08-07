"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Karatsuba, Toom-3, and Sparse Block Convolution multiplication package.
"""

from karatsuba.adaptive_karatsuba import (
    adaptive_karatsuba_multiply_iterative,
    adaptive_karatsuba_multiply_recursive,
)
from karatsuba.adaptive_multiply import (
    adaptive_multiply_iterative,
    adaptive_multiply_recursive,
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
from karatsuba.block_convolution import (
    BlockSpec,
    execute_block_convolution,
    partition_operand,
    slice_limbs,
)
from karatsuba.hybrid_oracle import HybridExhaustiveOracle
from karatsuba.hybrid_planner import (
    TOOM3_RUNTIME_MIN_BITS,
    TOOM3_STRUCTURAL_MIN_BITS,
    HybridPlanner,
    plausible_toom3_splits,
)
from karatsuba.hybrid_stats import HybridMultiplicationStats
from karatsuba.karatsuba_plan import KaratsubaPlan
from karatsuba.memo_cache import MemoCache, MemoEntry, canonical_pair
from karatsuba.memo_karatsuba import (
    memo_karatsuba_multiply_iterative,
    memo_karatsuba_multiply_recursive,
)
from karatsuba.multiplication_plan import MultiplicationPlan, PlanKind
from karatsuba.multiply_cost import (
    StructuralCostModel,
    estimate_cold_work_from_bits,
    karatsuba_cold_work,
)
from karatsuba.phase4_multiply import (
    SnapshotReplayView,
    SnapshotWarmView,
    phase4_multiply_iterative,
    phase4_multiply_recursive,
)
from karatsuba.phase4_planner import (
    MAX_BLOCK_PRODUCTS,
    MAX_BLOCKS_PER_OPERAND,
    MAX_DISCOVERED_HITS,
    PARTITION_BEAM_WIDTH,
    BlockConvolutionPlan,
    Phase4Plan,
    Phase4Planner,
    ProductHit,
)
from karatsuba.phase4_stats import Phase4MultiplicationStats
from karatsuba.planner import (
    PLANNER_MIN_BITS,
    OneLevelPlanner,
    PlannerCacheSynopsis,
    PlanningMode,
    plausible_splits,
)
from karatsuba.planner_oracle import StaticCacheExhaustiveOracle
from karatsuba.subrange_index import (
    CachedOperandRef,
    SubrangeFingerprintIndex,
    SubrangeMatch,
    compute_limb_fingerprint,
)
from karatsuba.toom3 import (
    is_toom3_eligible,
    toom3_multiply_iterative,
    toom3_multiply_recursive,
)

__all__ = [
    "DEFAULT_CUTOFF_BITS",
    "MAX_BLOCKS_PER_OPERAND",
    "MAX_BLOCK_PRODUCTS",
    "MAX_DISCOVERED_HITS",
    "PARTITION_BEAM_WIDTH",
    "PLANNER_MIN_BITS",
    "TOOM3_RUNTIME_MIN_BITS",
    "TOOM3_STRUCTURAL_MIN_BITS",
    "BlockConvolutionPlan",
    "BlockSpec",
    "CachedOperandRef",
    "HybridExhaustiveOracle",
    "HybridMultiplicationStats",
    "HybridPlanner",
    "KaratsubaPlan",
    "KaratsubaStats",
    "MemoCache",
    "MemoEntry",
    "MultiplicationPlan",
    "OneLevelPlanner",
    "Phase4MultiplicationStats",
    "Phase4Plan",
    "Phase4Planner",
    "PlanKind",
    "PlannerCacheSynopsis",
    "PlanningMode",
    "ProductHit",
    "SnapshotReplayView",
    "SnapshotWarmView",
    "StaticCacheExhaustiveOracle",
    "StructuralCostModel",
    "SubrangeFingerprintIndex",
    "SubrangeMatch",
    "adaptive_karatsuba_multiply_iterative",
    "adaptive_karatsuba_multiply_recursive",
    "adaptive_multiply_iterative",
    "adaptive_multiply_recursive",
    "canonical_pair",
    "compute_limb_fingerprint",
    "estimate_cold_work_from_bits",
    "execute_block_convolution",
    "integer_digits_base_n",
    "is_toom3_eligible",
    "karatsuba_cold_work",
    "karatsuba_multiply_iterative",
    "karatsuba_multiply_recursive",
    "karatsuba_split_inputs",
    "karatsuba_split_inputs_shift_subtract",
    "memo_karatsuba_multiply_iterative",
    "memo_karatsuba_multiply_recursive",
    "number_base",
    "number_base_bit_shift",
    "partition_operand",
    "phase4_multiply_iterative",
    "phase4_multiply_recursive",
    "plausible_splits",
    "plausible_toom3_splits",
    "schoolbook_multiply",
    "slice_limbs",
    "toom3_multiply_iterative",
    "toom3_multiply_recursive",
]
