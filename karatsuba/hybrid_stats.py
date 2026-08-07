"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

HybridMultiplicationStats dataclass extending KaratsubaStats with Toom-3 kernel tracking fields.
"""

from dataclasses import dataclass

from karatsuba.baseline import KaratsubaStats


@dataclass(slots=True)
class HybridMultiplicationStats(KaratsubaStats):
    karatsuba_nodes: int = 0
    toom3_nodes: int = 0
    toom3_candidates_evaluated: int = 0
    toom3_plans_selected: int = 0
    toom3_plans_rejected: int = 0
    toom3_cache_hits_predicted: int = 0
