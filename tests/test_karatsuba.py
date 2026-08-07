import random

import pytest

import karatsuba


def test_integer_digits_base_n() -> None:
    assert karatsuba.integer_digits_base_n(0) == 0
    assert karatsuba.integer_digits_base_n(1) == 1
    assert karatsuba.integer_digits_base_n(65535) == 1
    assert karatsuba.integer_digits_base_n(65536) == 2
    assert karatsuba.integer_digits_base_n(65536**2 - 1) == 2
    assert karatsuba.integer_digits_base_n(65536**2) == 3


@pytest.mark.parametrize(
    "a, b",
    [
        (0, 0),
        (0, 12345),
        (12345, 0),
        (1, 1),
        (65535, 65535),
        (65536, 65536),
        (65537, 65537),
        (65536**2 - 1, 65536**2 - 1),
        (65536**2, 65536**2),
        (65536**2 + 1, 65536**2 + 1),
        ((1 << 64) - 1, (1 << 64) - 1),  # all-ones 64-bit
        (1 << 100, 1 << 100),  # powers of two
        (10**50, 10**50),  # equal length
        (10**50, 10**100),  # 2:1 ratio
        (10**25, 10**100),  # 4:1 ratio
        (10**12, 10**96),  # 8:1 ratio
        (-12345, 67890),  # negative * positive
        (12345, -67890),  # positive * negative
        (-12345, -67890),  # negative * negative
        (-(10**50), 10**50),  # large signed
    ],
)
def test_karatsuba_edge_cases(a: int, b: int) -> None:
    expected = a * b
    assert karatsuba.schoolbook_multiply(a, b) == expected
    assert karatsuba.karatsuba_multiply_iterative(a, b) == expected
    assert karatsuba.karatsuba_multiply_recursive(a, b) == expected


def test_zero_width_cutoff_protection() -> None:
    # Cutoff of 1 bit should not cause infinite loop or error
    a = 123456789
    b = 987654321
    assert karatsuba.karatsuba_multiply_iterative(a, b, cutoff_bits=1) == a * b
    assert karatsuba.karatsuba_multiply_recursive(a, b, cutoff_bits=1) == a * b


def test_karatsuba_bit_length_parity() -> None:
    random.seed(42)
    bit_lengths = [1, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384]
    for nbits in bit_lengths:
        a = random.getrandbits(nbits)
        b = random.getrandbits(nbits)
        expected = a * b
        assert karatsuba.schoolbook_multiply(a, b) == expected
        assert karatsuba.karatsuba_multiply_iterative(a, b) == expected
        assert karatsuba.karatsuba_multiply_recursive(a, b) == expected


def test_stats_parity_invariant() -> None:
    random.seed(123)
    test_params = [
        (100, 256),
        (500, 256),
        (1500, 512),
        (4000, 1024),
    ]
    for bit_len, cutoff in test_params:
        a = random.getrandbits(bit_len)
        b = random.getrandbits(bit_len)

        iter_stats = karatsuba.KaratsubaStats()
        rec_stats = karatsuba.KaratsubaStats()

        ri = karatsuba.karatsuba_multiply_iterative(
            a, b, cutoff_bits=cutoff, stats=iter_stats
        )
        rr = karatsuba.karatsuba_multiply_recursive(
            a, b, cutoff_bits=cutoff, stats=rec_stats
        )

        assert ri == rr == a * b
        assert iter_stats.eval_nodes == rec_stats.eval_nodes
        assert iter_stats.splits == rec_stats.splits
        assert iter_stats.base_multiplications == rec_stats.base_multiplications
        assert iter_stats.base_limb_products == rec_stats.base_limb_products
        assert iter_stats.max_tree_depth == rec_stats.max_tree_depth
