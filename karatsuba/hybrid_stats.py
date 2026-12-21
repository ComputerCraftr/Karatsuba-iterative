# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Optional counters for the mixed multiplication engine."""

from dataclasses import dataclass, field

from karatsuba.baseline import KaratsubaStats


@dataclass(slots=True)
class HybridMultiplicationStats(KaratsubaStats):
    """Count chosen algorithms and shifts without recording operand values."""

    karatsuba_nodes: int = 0
    toom3_nodes: int = 0
    split_counts: dict[tuple[int, int], int] = field(default_factory=dict)
