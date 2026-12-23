# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Stack-driven multiplication with per-node memoization and adaptive bit splits."""

from time import perf_counter_ns
from typing import TYPE_CHECKING

from karatsuba.baseline import KaratsubaStats, number_base_bit_shift
from karatsuba.hybrid_stats import HybridMultiplicationStats
from karatsuba.planner import PlannerCacheSynopsis
from karatsuba.splits import choose_split
from karatsuba.toom3 import interpolate

if TYPE_CHECKING:
    from karatsuba.memo_cache import MemoCache

# A zero operation visits a child. Positive operations combine its children.
_VISIT, _NEGATE, _K2, _T3 = 0, -1, 2, 3
_MIN_SEARCH_BITS = 768
type _Frame = tuple[int, int, int, int]
type _Value = tuple[int, int]


def _combine(values: list[_Value], kind: int, shift: int) -> _Value:
    if kind == _K2:
        high, wh = values.pop()
        total, wt = values.pop()
        low, wl = values.pop()
        return (high << (2 * shift)) + ((total - high - low) << shift) + low, wh + wt + wl

    c4, wi = values.pop()
    p2, w2 = values.pop()
    pn, wn = values.pop()
    p1, w1 = values.pop()
    c0, w0 = values.pop()
    product = interpolate(shift, (c0, p1, pn, p2, c4))
    return product, w0 + w1 + wn + w2 + wi


def _schedule(stack: list[_Frame], frame: _Frame, depth: int) -> None:
    kind, x, y, shift = frame
    stack.append(frame)
    mask = (1 << shift) - 1
    a, b = x & mask, y & mask
    u, v = x >> shift, y >> shift
    if kind == _K2:
        stack.append((_VISIT, u, v, depth))
        stack.append((_VISIT, a + u, b + v, depth))
    else:
        c, d = u & mask, v & mask
        e, f = u >> shift, v >> shift
        stack.append((_VISIT, e, f, depth))
        stack.append((_VISIT, a + 2 * c + 4 * e, b + 2 * d + 4 * f, depth))
        # Only evaluation at -1 may be signed. Cache magnitudes even on hits.
        left, right = a - c + e, b - d + f
        if (left < 0) != (right < 0):
            stack.append((_NEGATE, 0, 0, 0))
        stack.append((_VISIT, abs(left), abs(right), depth))
        stack.append((_VISIT, a + c + e, b + d + f, depth))
    stack.append((_VISIT, a, b, depth))


def adaptive_multiply_iterative(  # noqa: PLR0913
    multiplicand: int,
    multiplier: int,
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
    *,
    synopsis: PlannerCacheSynopsis | None = None,
    toom3_min_bits: int = 512,
) -> int:
    """Multiply signed integers, consulting the shared cache at each child."""
    if not multiplicand or not multiplier:
        return 0
    root_x, root_y = abs(multiplicand), abs(multiplier)
    if cache.enabled:
        root = cache.get(root_x, root_y)
        if root is not None:
            if stats is not None:
                stats.eval_nodes += 1
                stats.max_tree_depth = max(stats.max_tree_depth, 1)
                stats.max_frame_stack_size = max(stats.max_frame_stack_size, 1)
            return -root.product if (multiplicand < 0) != (multiplier < 0) else root.product
    product, _ = _multiply_miss(
        root_x, root_y, cache, stats, synopsis=synopsis, toom3_min_bits=toom3_min_bits
    )
    return -product if (multiplicand < 0) != (multiplier < 0) else product


def _multiply_miss(  # noqa: C901, PLR0913, PLR0912, PLR0915 -- single stack loop
    root_x: int,
    root_y: int,
    cache: MemoCache,
    stats: KaratsubaStats | None,
    *,
    synopsis: PlannerCacheSynopsis | None,
    toom3_min_bits: int,
) -> _Value:
    """Compute an already probed positive pair, even when admission fails."""
    cutoff = max(cache.cutoff_bits, number_base_bit_shift)
    floor = cache.min_cache_bits
    stack: list[_Frame] = [(_VISIT, root_x, root_y, 1)]
    values: list[_Value] = []
    while stack:
        if stats is not None:
            stats.max_frame_stack_size = max(stats.max_frame_stack_size, len(stack))
            stats.max_val_stack_size = max(stats.max_val_stack_size, len(values))
        op, x, y, arg = stack.pop()
        if op == _NEGATE:
            value, work = values.pop()
            values.append((-value, work))
            continue
        if op != _VISIT:
            value, work = _combine(values, op, arg)
            # Only the root combine has no pending parent.
            admit = cache.enabled and (
                not stack or (x.bit_length() >= floor and y.bit_length() >= floor)
            )
        else:
            if stats is not None:
                stats.eval_nodes += 1
                stats.max_tree_depth = max(stats.max_tree_depth, arg)
            bx, by = x.bit_length(), y.bit_length()
            admit = cache.enabled and (arg == 1 or (bx >= floor and by >= floor))
            if arg != 1 and admit:
                entry = cache.get(x, y)
                if entry is not None:
                    values.append((entry.product, entry.recompute_work))
                    continue
            if bx > cutoff and by > cutoff:
                if arg == 1 and synopsis is None and len(cache):
                    synopsis = PlannerCacheSynopsis.recent(cache)
                hints = synopsis if bx >= _MIN_SEARCH_BITS and by >= _MIN_SEARCH_BITS else None
                start = perf_counter_ns() if stats is not None else 0
                kind, shift = choose_split(x, y, cache, hints, toom3_min_bits, stats=stats)
                if stats is not None:
                    stats.planner_time_ns += perf_counter_ns() - start
                    stats.splits += 1
                    stats.nodes_encountered += 1
                    if hints and hints.valuable_widths:
                        stats.nodes_eligible += 1
                        stats.planner_invocations += 1
                    else:
                        stats.planner_bypasses += 1
                    if isinstance(stats, HybridMultiplicationStats):
                        stats.karatsuba_nodes += kind == _K2
                        stats.toom3_nodes += kind == _T3
                        stats.split_counts[kind, shift] = (
                            stats.split_counts.get((kind, shift), 0) + 1
                        )
                _schedule(stack, (kind, x, y, shift), arg + 1)
                continue
            value = x * y
            work = ((bx + 15) >> 4) * ((by + 15) >> 4)
            if stats is not None:
                stats.base_multiplications += 1
                stats.base_limb_products += work
        if admit:
            cache.insert(x, y, value, work)
        values.append((value, work))
    return values[0]
