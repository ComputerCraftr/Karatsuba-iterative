"""Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka.

Counters for sparse block convolution.
"""

from dataclasses import dataclass

from karatsuba.hybrid_stats import HybridMultiplicationStats


@dataclass(slots=True)
class Phase4MultiplicationStats(HybridMultiplicationStats):
    """Counters for block multiplication and adaptive execution."""

    block_convolution_nodes: int = 0
    total_matrix_cells: int = 0
    unique_product_nodes: int = 0
    externally_cached_product_nodes: int = 0
    newly_computed_product_nodes: int = 0
    block_planner_ns: int = 0
    block_searches: int = 0
