"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Phase4Planner for joint Phase 3 (K2/T3) and Sparse Block Convolution candidate evaluation.
Includes ProductHit bounded beam search over subrange hit boundaries.
"""

from dataclasses import dataclass

from karatsuba.baseline import number_base_bit_shift
from karatsuba.block_convolution import BlockSpec, partition_operand, slice_limbs
from karatsuba.hybrid_planner import TOOM3_STRUCTURAL_MIN_BITS, HybridPlanner
from karatsuba.memo_cache import MemoCache
from karatsuba.multiplication_plan import MultiplicationPlan
from karatsuba.multiply_cost import estimate_cold_work_from_bits
from karatsuba.planner import PlannerCacheSynopsis
from karatsuba.subrange_index import SubrangeFingerprintIndex

MAX_DISCOVERED_HITS = 16
MAX_BLOCKS_PER_OPERAND = 8
MAX_BLOCK_PRODUCTS = 64
PARTITION_BEAM_WIDTH = 4


@dataclass(frozen=True, slots=True)
class ProductHit:
    x_interval: tuple[int, int]  # (start_limb, limb_count)
    y_interval: tuple[int, int]  # (start_limb, limb_count)
    estimated_saved_work: float


@dataclass(frozen=True, slots=True)
class BlockConvolutionPlan:
    x_block_specs: tuple[BlockSpec, ...]
    y_block_specs: tuple[BlockSpec, ...]
    estimated_residual_cost: float
    predicted_cached_products: int


Phase4Plan = MultiplicationPlan | BlockConvolutionPlan


def _are_intervals_compatible(
    selected_x: list[tuple[int, int]],
    selected_y: list[tuple[int, int]],
    cand_x: tuple[int, int],
    cand_y: tuple[int, int],
) -> bool:
    """Checks that intervals are either identical or completely disjoint (no partial overlaps)."""
    for sx in selected_x:
        if sx != cand_x:
            start1, end1 = sx[0], sx[0] + sx[1]
            start2, end2 = cand_x[0], cand_x[0] + cand_x[1]
            if max(start1, start2) < min(end1, end2):
                return False  # Partial overlap on x

    for sy in selected_y:
        if sy != cand_y:
            start1, end1 = sy[0], sy[0] + sy[1]
            start2, end2 = cand_y[0], cand_y[0] + cand_y[1]
            if max(start1, start2) < min(end1, end2):
                return False  # Partial overlap on y

    return True


class Phase4Planner:
    def __init__(self, hybrid_planner: HybridPlanner | None = None) -> None:
        self.hybrid_planner: HybridPlanner = (
            hybrid_planner if hybrid_planner is not None else HybridPlanner()
        )

    def plan(
        self,
        x: int,
        y: int,
        cache: MemoCache,
        synopsis: PlannerCacheSynopsis | None = None,
        toom3_min_bits: int = TOOM3_STRUCTURAL_MIN_BITS,
    ) -> Phase4Plan:
        cutoff = cache.cutoff_bits
        bx, by = abs(x).bit_length(), abs(y).bit_length()
        d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
        d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift

        p3_plan = self.hybrid_planner.plan(
            x, y, cache, synopsis, toom3_min_bits=toom3_min_bits
        )
        best_plan: Phase4Plan = p3_plan
        best_cost = p3_plan.estimated_residual_cost

        if len(cache) == 0:
            return best_plan

        index = SubrangeFingerprintIndex(cache, max_widths=16)
        x_matches = index.discover_matches(x)
        y_matches = index.discover_matches(y)

        product_hits: list[ProductHit] = []
        for mx in x_matches:
            for my in y_matches:
                if cache.peek(mx.cached_ref.value, my.cached_ref.value) is not None:
                    saved_w = estimate_cold_work_from_bits(
                        mx.limb_count * number_base_bit_shift,
                        my.limb_count * number_base_bit_shift,
                        cutoff,
                    )
                    product_hits.append(
                        ProductHit(
                            x_interval=(mx.start_limb, mx.limb_count),
                            y_interval=(my.start_limb, my.limb_count),
                            estimated_saved_work=saved_w,
                        )
                    )

        if not product_hits:
            return best_plan

        product_hits.sort(key=lambda h: h.estimated_saved_work, reverse=True)
        bounded_hits = product_hits[:MAX_DISCOVERED_HITS]

        beam: list[tuple[float, list[ProductHit]]] = [(0.0, [])]

        for hit in bounded_hits:
            new_candidates: list[tuple[float, list[ProductHit]]] = []
            for saved_work, selected in beam:
                sel_x = [h.x_interval for h in selected]
                sel_y = [h.y_interval for h in selected]
                if _are_intervals_compatible(
                    sel_x, sel_y, hit.x_interval, hit.y_interval
                ):
                    new_candidates.append(
                        (saved_work + hit.estimated_saved_work, selected + [hit])
                    )

            beam.extend(new_candidates)
            beam.sort(key=lambda item: item[0], reverse=True)
            beam = beam[:PARTITION_BEAM_WIDTH]

        for _saved_work, selected_hits in beam:
            if not selected_hits:
                continue

            # Deduplicate specs for operand partitioning while preserving bounds
            unique_x_hit_specs = tuple(
                dict.fromkeys(
                    BlockSpec(start_limb=h.x_interval[0], limb_count=h.x_interval[1])
                    for h in selected_hits
                ).keys()
            )
            unique_y_hit_specs = tuple(
                dict.fromkeys(
                    BlockSpec(start_limb=h.y_interval[0], limb_count=h.y_interval[1])
                    for h in selected_hits
                ).keys()
            )

            full_x_specs = partition_operand(d1, unique_x_hit_specs)
            full_y_specs = partition_operand(d2, unique_y_hit_specs)

            if (
                len(full_x_specs) > MAX_BLOCKS_PER_OPERAND
                or len(full_y_specs) > MAX_BLOCKS_PER_OPERAND
            ):
                continue
            if len(full_x_specs) * len(full_y_specs) > MAX_BLOCK_PRODUCTS:
                continue

            res_cost = 0.0
            cached_cnt = 0

            for spec_x in full_x_specs:
                val_x = slice_limbs(x, spec_x)
                for spec_y in full_y_specs:
                    val_y = slice_limbs(y, spec_y)
                    if val_x == 0 or val_y == 0:
                        continue
                    if cache.peek(val_x, val_y) is not None:
                        cached_cnt += 1
                    else:
                        res_cost += estimate_cold_work_from_bits(
                            spec_x.limb_count * number_base_bit_shift,
                            spec_y.limb_count * number_base_bit_shift,
                            cutoff,
                        )

            block_plan = BlockConvolutionPlan(
                x_block_specs=full_x_specs,
                y_block_specs=full_y_specs,
                estimated_residual_cost=res_cost,
                predicted_cached_products=cached_cnt,
            )

            if res_cost < best_cost:
                best_cost = res_cost
                best_plan = block_plan

        return best_plan
