"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Immutable multiplication plan dataclass supporting Karatsuba and Toom-3 kernel choices.
"""

from dataclasses import dataclass
from enum import Enum


class PlanKind(Enum):
    KARATSUBA = "karatsuba"
    TOOM3 = "toom3"


@dataclass(frozen=True, slots=True)
class MultiplicationPlan:
    kind: PlanKind
    split_bits: int  # m_limbs * number_base_bit_shift
    estimated_residual_cost: float
    predicted_hit_count: int
    predicted_avoided_work: float
    is_adaptive: bool
