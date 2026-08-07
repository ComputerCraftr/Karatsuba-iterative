"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Synthetic workload generators for memoization research (Workloads A through H + Phase 2 Off-Midpoint Workloads).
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
    """Workload D: Midpoint-aligned low subtree (X in low bits of A, Y in low bits of B)."""
    rnd = random.Random(seed)
    x = rnd.getrandbits(fixed_bits) | (1 << (fixed_bits - 1))
    y = rnd.getrandbits(fixed_bits) | (1 << (fixed_bits - 1))

    pairs = []
    rand_bits = total_bits - fixed_bits
    for _ in range(count):
        r_a = rnd.getrandbits(rand_bits)
        r_b = rnd.getrandbits(rand_bits)
        a = (r_a << fixed_bits) | x
        b = (r_b << fixed_bits) | y
        pairs.append((a, b))
    return pairs


def generate_workload_off_midpoint_lsb(
    count: int, total_bits: int, cached_bits: int, seed: int = 42
) -> tuple[tuple[int, int], list[tuple[int, int]]]:
    """Generates an off-midpoint cached least-significant block (LSB prefix) and test pairs."""
    rnd = random.Random(seed)
    cached_x = rnd.getrandbits(cached_bits) | (1 << (cached_bits - 1))
    cached_y = rnd.getrandbits(cached_bits) | (1 << (cached_bits - 1))

    pairs = []
    rand_bits = total_bits - cached_bits
    for _ in range(count):
        r_a = rnd.getrandbits(rand_bits)
        r_b = rnd.getrandbits(rand_bits)
        a = (r_a << cached_bits) | cached_x
        b = (r_b << cached_bits) | cached_y
        pairs.append((a, b))
    return (cached_x, cached_y), pairs


def generate_workload_off_midpoint_msb(
    count: int, total_bits: int, cached_bits: int, seed: int = 42
) -> tuple[tuple[int, int], list[tuple[int, int]]]:
    """Generates an off-midpoint cached most-significant block (MSB suffix) and test pairs."""
    rnd = random.Random(seed)
    cached_x = rnd.getrandbits(cached_bits) | (1 << (cached_bits - 1))
    cached_y = rnd.getrandbits(cached_bits) | (1 << (cached_bits - 1))

    pairs = []
    shift = total_bits - cached_bits
    for _ in range(count):
        r_a = rnd.getrandbits(shift)
        r_b = rnd.getrandbits(shift)
        a = (cached_x << shift) | r_a
        b = (cached_y << shift) | r_b
        pairs.append((a, b))
    return (cached_x, cached_y), pairs
