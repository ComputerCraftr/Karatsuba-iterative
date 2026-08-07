"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Immutable plan dataclass for Karatsuba splitting decisions.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class KaratsubaPlan:
    split_bits: int
    estimated_cost: float
    predicted_hit_count: int
    predicted_avoided_work: float
    is_adaptive: bool
