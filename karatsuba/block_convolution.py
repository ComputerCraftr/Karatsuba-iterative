"""Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka.

Irregular Block Partitioning, Sparse Block Matrix DAG Convolution, and Reconstruction Engine.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from karatsuba.adaptive_multiply import adaptive_multiply_iterative
from karatsuba.baseline import KaratsubaStats, number_base_bit_shift
from karatsuba.memo_cache import MemoCache, canonical_pair
from karatsuba.phase4_stats import Phase4MultiplicationStats

if TYPE_CHECKING:
    from karatsuba.planner import PlannerCacheSynopsis


@dataclass(frozen=True, slots=True)
class BlockSpec:
    """A contiguous range of operand limbs."""

    start_limb: int
    limb_count: int


def slice_limbs(operand: int, spec: BlockSpec) -> int:
    """Extract the specified limbs."""
    shift = spec.start_limb * number_base_bit_shift
    mask = (1 << (spec.limb_count * number_base_bit_shift)) - 1
    return (abs(operand) >> shift) & mask


def partition_operand(total_limbs: int, specs: tuple[BlockSpec, ...]) -> tuple[BlockSpec, ...]:
    """Cover the operand limbs exactly once, without gaps or overlaps."""
    if not specs:
        return (BlockSpec(start_limb=0, limb_count=total_limbs),)

    sorted_specs = sorted(specs, key=lambda s: s.start_limb)
    full_partition: list[BlockSpec] = []
    current_limb = 0

    for s in sorted_specs:
        if (
            s.start_limb < current_limb
            or s.limb_count <= 0
            or s.start_limb + s.limb_count > total_limbs
        ):
            msg = "Block ranges must be positive, disjoint and within the operand"
            raise ValueError(msg)
        if s.start_limb > current_limb:
            full_partition.append(
                BlockSpec(start_limb=current_limb, limb_count=s.start_limb - current_limb)
            )
        full_partition.append(s)
        current_limb = s.start_limb + s.limb_count

    if current_limb < total_limbs:
        full_partition.append(
            BlockSpec(start_limb=current_limb, limb_count=total_limbs - current_limb)
        )

    return tuple(full_partition)


def execute_block_convolution(  # noqa: PLR0913, PLR0917
    x: int,
    y: int,
    x_specs: tuple[BlockSpec, ...],
    y_specs: tuple[BlockSpec, ...],
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
    *,
    synopsis: PlannerCacheSynopsis | None = None,
    toom3_min_bits: int = 512,
) -> int:
    """Execute irregular block convolution over operand partitions."""
    bx, by = abs(x).bit_length(), abs(y).bit_length()
    lx = (bx + number_base_bit_shift - 1) // number_base_bit_shift
    ly = (by + number_base_bit_shift - 1) // number_base_bit_shift

    full_x_specs = partition_operand(lx, x_specs)
    full_y_specs = partition_operand(ly, y_specs)

    # Slice values
    x_blocks = [(spec, slice_limbs(x, spec)) for spec in full_x_specs]
    y_blocks = [(spec, slice_limbs(y, spec)) for spec in full_y_specs]

    # Build product matrix DAG
    total_cells = len(x_blocks) * len(y_blocks)
    pair_cells: dict[tuple[int, int], list[tuple[int, int]]] = {}

    for spec_x, val_x in x_blocks:
        for spec_y, val_y in y_blocks:
            if not val_x or not val_y:
                continue
            cpair = canonical_pair(val_x, val_y)
            shifts = (
                spec_x.start_limb * number_base_bit_shift,
                spec_y.start_limb * number_base_bit_shift,
            )
            pair_cells.setdefault(cpair, []).append(shifts)

    unique_nodes = len(pair_cells)
    ext_cached = 0
    newly_comp = 0

    accumulated_sum = 0
    work = 0

    for (val_u, val_v), shift_list in pair_cells.items():
        centry = cache.get(val_u, val_v)
        if centry is not None:
            cprod = centry.product
            ext_cached += 1
        else:
            cprod = adaptive_multiply_iterative(
                val_u, val_v, cache, stats, synopsis=synopsis, toom3_min_bits=toom3_min_bits
            )
            newly_comp += 1
            centry = cache.peek(val_u, val_v)
        if centry is not None:
            work += centry.recompute_work

        for shift_x, shift_y in shift_list:
            total_shift = shift_x + shift_y
            accumulated_sum += cprod << total_shift

    if stats is not None and isinstance(stats, Phase4MultiplicationStats):
        stats.block_convolution_nodes += 1
        stats.total_matrix_cells += total_cells
        stats.unique_product_nodes += unique_nodes
        stats.externally_cached_product_nodes += ext_cached
        stats.newly_computed_product_nodes += newly_comp

    if cache.enabled and cache.peek(x, y) is None:
        cache.insert(x, y, accumulated_sum, work)
    return -accumulated_sum if (x < 0) != (y < 0) else accumulated_sum
