"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Synthetic workload generators for memoization research (Workloads A through H).
"""

import random


def generate_workload_a_independent_random(
    count: int, bit_len: int, seed: int = 42
) -> list[tuple[int, int]]:
    """Workload A: Independent random numbers."""
    rnd = random.Random(seed)
    return [(rnd.getrandbits(bit_len), rnd.getrandbits(bit_len)) for _ in range(count)]


def generate_workload_b_exact_repeated_pair(
    count: int, bit_len: int, seed: int = 42
) -> list[tuple[int, int]]:
    """Workload B: Exact repeated pair."""
    rnd = random.Random(seed)
    pair = (rnd.getrandbits(bit_len), rnd.getrandbits(bit_len))
    return [pair for _ in range(count)]


def generate_workload_c_repeated_a_random_b(
    count: int, bit_len: int, seed: int = 42
) -> list[tuple[int, int]]:
    """Workload C: Fixed A, independent random B."""
    rnd = random.Random(seed)
    fixed_a = rnd.getrandbits(bit_len)
    return [(fixed_a, rnd.getrandbits(bit_len)) for _ in range(count)]


def generate_workload_d_aligned_low_subtree(
    count: int, total_bits: int, fixed_bits: int, seed: int = 42
) -> list[tuple[int, int]]:
    """Workload D: Fixed aligned low subtree (X in low bits of A, Y in low bits of B)."""
    rnd = random.Random(seed)
    x = rnd.getrandbits(fixed_bits)
    y = rnd.getrandbits(fixed_bits)

    pairs = []
    rand_bits = total_bits - fixed_bits
    for _ in range(count):
        r_a = rnd.getrandbits(rand_bits)
        r_b = rnd.getrandbits(rand_bits)
        a = (r_a << fixed_bits) | x
        b = (r_b << fixed_bits) | y
        pairs.append((a, b))
    return pairs


def generate_workload_e_aligned_high_subtree(
    count: int, total_bits: int, fixed_bits: int, seed: int = 42
) -> list[tuple[int, int]]:
    """Workload E: Fixed aligned high subtree (X in high bits of A, Y in high bits of B)."""
    rnd = random.Random(seed)
    x = rnd.getrandbits(fixed_bits)
    y = rnd.getrandbits(fixed_bits)

    shift = total_bits - fixed_bits
    pairs = []
    for _ in range(count):
        r_a = rnd.getrandbits(shift)
        r_b = rnd.getrandbits(shift)
        a = (x << shift) | r_a
        b = (y << shift) | r_b
        pairs.append((a, b))
    return pairs


def generate_workload_g_hot_block_pool(
    count: int, block_bits: int, blocks_per_num: int, pool_size: int = 4, seed: int = 42
) -> list[tuple[int, int]]:
    """Workload G: Numbers assembled from a finite hot block pool aligned to limb boundaries."""
    rnd = random.Random(seed)
    pool = [rnd.getrandbits(block_bits) for _ in range(pool_size)]

    pairs = []
    for _ in range(count):
        a = 0
        b = 0
        for i in range(blocks_per_num):
            blk_a = rnd.choice(pool)
            blk_b = rnd.choice(pool)
            a |= blk_a << (i * block_bits)
            b |= blk_b << (i * block_bits)
        pairs.append((a, b))
    return pairs


def generate_workload_h_product_chaining(
    count: int, bit_len: int, seed: int = 42
) -> list[tuple[int, int]]:
    """Workload H: Previous products reused as later operands."""
    rnd = random.Random(seed)
    pairs = []
    prev = rnd.getrandbits(bit_len)
    for _ in range(count):
        nxt = rnd.getrandbits(bit_len)
        pairs.append((prev, nxt))
        # Mask to keep bit length bounded
        prev = ((prev * nxt) & ((1 << bit_len) - 1)) | 1
    return pairs
