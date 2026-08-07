"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Phase4MultiplicationStats dataclass extending HybridMultiplicationStats with Block Convolution tracking.
"""

from dataclasses import dataclass

from karatsuba.hybrid_stats import HybridMultiplicationStats


@dataclass(slots=True)
class Phase4MultiplicationStats(HybridMultiplicationStats):
    block_convolution_nodes: int = 0
    total_matrix_cells: int = 0
    unique_product_nodes: int = 0
    externally_cached_product_nodes: int = 0
    newly_computed_product_nodes: int = 0
