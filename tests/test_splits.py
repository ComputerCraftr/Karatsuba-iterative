# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Tests for cache-guided split choices."""

from karatsuba.memo_cache import MemoCache
from karatsuba.planner import PlannerCacheSynopsis
from karatsuba.splits import _candidates, choose_split


def test_empty_hints_use_conventional_splits() -> None:
    """Exercise cache-guided selection."""
    cache = MemoCache()
    x = (1 << 1535) + 1
    assert choose_split(x, x, cache, None, 1024) == (3, 512)
    assert choose_split(x, x, cache, None, 2048) == (2, 768)


def test_stale_hint_does_not_select_uncached_split() -> None:
    """Exercise cache-guided selection."""
    cache = MemoCache()
    x = (1 << 1535) + 123
    y = (1 << 1534) + 456
    hints = PlannerCacheSynopsis((640,))
    assert choose_split(x, y, cache, hints, 2048) == (2, 768)


def test_cached_low_parts_can_change_split() -> None:
    """Exercise cache-guided selection."""
    cache = MemoCache()
    x = (1 << 1535) + (1 << 700) + (1 << 639) + 123
    y = (1 << 1534) + (1 << 701) + (1 << 639) + 456
    mask = (1 << 640) - 1
    cache.insert(x & mask, y & mask, (x & mask) * (y & mask), 10000)
    assert choose_split(x, y, cache, PlannerCacheSynopsis((640,)), 2048) == (2, 640)


def test_toom_high_chunk_candidate() -> None:
    """Include legal Toom splits exposing a high chunk."""
    assert (3, 640) in _candidates((256,), 96, 96, legal_toom=True)
