import random

from karatsuba.memo_cache import MemoCache
from karatsuba.subrange_index import SubrangeIndex


def test_subrange_mask_basic() -> None:
    cache = MemoCache(cutoff_bits=16)

    # Insert a known 512-bit block into cache
    random.seed(42)
    cached_val_a = random.getrandbits(512)
    cached_val_b = random.getrandbits(512)
    cache.insert(cached_val_a, cached_val_b, cached_val_a * cached_val_b, recompute_work=100)

    # Embed cached_val_a inside a 1536-bit number x at limb offset 16 (256 bits)
    prefix = random.getrandbits(256)
    suffix = random.getrandbits(768)
    x = prefix + (cached_val_a << 256) + (suffix << 768)

    index = SubrangeIndex(cache, max_widths=8)
    matches = index.discover_matches(x)

    assert len(matches) > 0
    match = matches[0]
    assert match.start_limb == 16  # 256 bits / 16 = 16 limbs
    assert match.limb_count == 32  # 512 bits / 16 = 32 limbs
    assert match.value == cached_val_a


def test_swapped_uneven_widths_and_limits() -> None:
    cache = MemoCache()
    wide, short = (1 << 95) + 3, 7
    cache.insert(wide, short, wide * short, 6)
    index = SubrangeIndex(cache)
    assert index.discover_matches(wide)[0].limb_count == 6
    assert index.discover_matches(short)[0].limb_count == 1
    repeated = sum(short << (i * 16) for i in range(10))
    assert len(index.discover_matches(repeated, max_matches=3)) == 3
