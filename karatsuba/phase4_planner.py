"""Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka.

Phase4Planner for joint Phase 3 (K2/T3) and Sparse Block Convolution candidate evaluation.
Includes ProductHit bounded beam search over subrange hit boundaries.
"""

from dataclasses import dataclass
from time import perf_counter_ns
from typing import TYPE_CHECKING

from karatsuba.baseline import number_base_bit_shift
from karatsuba.block_convolution import BlockSpec, partition_operand, slice_limbs
from karatsuba.memo_cache import canonical_pair
from karatsuba.multiply_cost import estimate_cold_work_from_bits
from karatsuba.subrange_index import SubrangeIndex

if TYPE_CHECKING:
    from collections.abc import Callable

    from karatsuba.memo_cache import MemoCache
    from karatsuba.planner import PlannerCacheSynopsis
    from karatsuba.runtime_cost_model import RuntimeCostProfile

MAX_DISCOVERED_HITS = 16
MAX_BLOCKS_PER_OPERAND = 8
MAX_BLOCK_PRODUCTS = 64
PARTITION_BEAM_WIDTH = 4
_MAX_INDEX_ENTRIES = 4096
_MAX_PAIR_CHECKS = 256


@dataclass(frozen=True, slots=True)
class ProductHit:
    """A pair of cached interior blocks."""

    x_interval: tuple[int, int]  # (start_limb, limb_count)
    y_interval: tuple[int, int]  # (start_limb, limb_count)
    estimated_saved_work: float


@dataclass(frozen=True, slots=True)
class BlockConvolutionPlan:
    """Block partitions selected for multiplication."""

    x_block_specs: tuple[BlockSpec, ...]
    y_block_specs: tuple[BlockSpec, ...]
    estimated_residual_cost: float
    predicted_cached_products: int


def _are_intervals_compatible(
    selected_x: list[tuple[int, int]],
    selected_y: list[tuple[int, int]],
    cand_x: tuple[int, int],
    cand_y: tuple[int, int],
) -> bool:
    """Check that intervals are identical or disjoint."""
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
    """Select block partitions using cached interior products."""

    def __init__(
        self,
        *,
        profile: RuntimeCostProfile | None = None,
        clock_ns: Callable[[], int] = perf_counter_ns,
        budget_fraction: float = 0.05,
    ) -> None:
        """Optionally gate discovery and acceptance with local nanosecond prices."""
        if not 0 < budget_fraction <= 1:
            msg = "invalid planning budget"
            raise ValueError(msg)
        self.profile = profile
        self.clock_ns = clock_ns
        self.budget_fraction = budget_fraction

    def plan(  # noqa: C901, PLR0912, PLR0915, PLR0911
        self,
        x: int,
        y: int,
        cache: MemoCache,
        *,
        synopsis: PlannerCacheSynopsis | None = None,
        toom3_min_bits: int = 512,
    ) -> BlockConvolutionPlan | None:
        """Find a profitable partition, if one exists."""
        cutoff = cache.cutoff_bits
        bx, by = abs(x).bit_length(), abs(y).bit_length()
        d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
        d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift

        if len(cache) == 0:
            return None

        best_plan: BlockConvolutionPlan | None = None
        profile = self.profile
        start = deadline = incumbent = 0
        if profile:
            start = self.clock_ns()
            if (
                profile.engine != "iterative"
                or len(cache) > _MAX_INDEX_ENTRIES
                or cache.total_retained_bytes > 8 * 1024 * 1024
                or cutoff != profile.cutoff
                or cache.min_cache_bits != profile.floor
                or min(bx, by) <= cutoff
                or max(bx, by) > profile.max_bits
                or not cache.enabled
            ):
                return None
            # Reserve two 4x4 matrix setups for candidate generation.
            # Bound work before materializing a cache snapshot, including when
            # hints are absent or stale. They never authorize a block hit.
            scan_cost = (d1 + d2) * profile.scan + (32 + len(cache)) * profile.cell
            if scan_cost > profile.price(x, y) * self.budget_fraction:
                return None
            incumbent = profile.incumbent(x, y, cache, synopsis, toom3_min_bits=toom3_min_bits)
            deadline = start + int(incumbent * self.budget_fraction)
            if self.clock_ns() + scan_cost > deadline:
                return None
            best_cost = float(incumbent)
        else:
            best_cost = estimate_cold_work_from_bits(bx, by, cutoff)

        def expired() -> bool:
            return self.clock_ns() > deadline

        index = SubrangeIndex(cache, max_widths=16, expired=expired if profile else None)
        x_matches = index.discover_matches(x, expired=expired if profile else None)
        y_matches = index.discover_matches(y, expired=expired if profile else None)

        if profile and len(x_matches) * len(y_matches) > _MAX_PAIR_CHECKS:
            return None
        product_hits: list[ProductHit] = []
        for mx in x_matches:
            if profile and self.clock_ns() > deadline:
                return None
            for my in y_matches:
                if cache.peek(mx.value, my.value) is not None:
                    saved_w = (
                        profile.price(mx.value, my.value)
                        if profile
                        else estimate_cold_work_from_bits(
                            mx.limb_count * number_base_bit_shift,
                            my.limb_count * number_base_bit_shift,
                            cutoff,
                        )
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
            if profile and expired():
                return None
            new_candidates: list[tuple[float, list[ProductHit]]] = []
            for saved_work, selected in beam:
                sel_x = [h.x_interval for h in selected]
                sel_y = [h.y_interval for h in selected]
                if _are_intervals_compatible(sel_x, sel_y, hit.x_interval, hit.y_interval):
                    new_candidates.append((saved_work + hit.estimated_saved_work, [*selected, hit]))

            beam.extend(new_candidates)
            beam.sort(key=lambda item: item[0], reverse=True)
            beam = beam[:PARTITION_BEAM_WIDTH]

        seen: set[tuple[tuple[BlockSpec, ...], tuple[BlockSpec, ...]]] = set()
        for _saved_work, selected_hits in beam:
            if profile and self.clock_ns() > deadline:
                return None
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

            partition = full_x_specs, full_y_specs
            if partition in seen:
                continue
            seen.add(partition)
            xs = [slice_limbs(x, spec) for spec in full_x_specs]
            ys = [slice_limbs(y, spec) for spec in full_y_specs]
            nodes = {canonical_pair(u, v) for u in xs if u for v in ys if v}
            missing = [(u, v) for u, v in nodes if cache.peek(u, v) is None]
            cached_cnt = len(nodes) - len(missing)
            if profile:
                res_cost = float(
                    len(xs) * len(ys) * profile.cell
                    + len(nodes) * profile.probe
                    + sum(profile.price(u, v) for u, v in missing)
                )
            else:
                res_cost = sum(
                    estimate_cold_work_from_bits(u.bit_length(), v.bit_length(), cutoff)
                    for u, v in missing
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

        if profile:
            end = self.clock_ns()
            if end > deadline or best_cost + end - start + max(5000, incumbent * 0.1) >= incumbent:
                return None
        return best_plan
