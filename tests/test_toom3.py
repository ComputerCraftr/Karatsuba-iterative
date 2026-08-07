import random

from karatsuba import KaratsubaStats
from karatsuba.toom3 import (
    is_toom3_eligible,
    toom3_multiply_iterative,
    toom3_multiply_recursive,
)


def test_toom3_correctness_and_signed() -> None:
    random.seed(42)
    for bit_len in [128, 256, 512, 1024, 2048, 4096]:
        for _ in range(5):
            a = random.getrandbits(bit_len)
            if random.random() > 0.5:
                a = -a
            b = random.getrandbits(bit_len)
            if random.random() > 0.5:
                b = -b

            expected = a * b
            res_it = toom3_multiply_iterative(a, b, cutoff_bits=16)
            res_rec = toom3_multiply_recursive(a, b, cutoff_bits=16)

            assert res_it == expected
            assert res_rec == expected


def test_toom3_signed_cancellation_evaluation() -> None:
    """Tests p_-1 = (x0 - x1 + x2)(y0 - y1 + y2) when (x0 - x1 + x2) is negative."""
    # Construct x such that x1 > x0 + x2
    m_shift = 16 * 16  # 256 bits per chunk
    mask = (1 << m_shift) - 1

    x0 = 100
    x1 = mask  # Very large
    x2 = 100
    x = x0 + (x1 << m_shift) + (x2 << (2 * m_shift))

    y0 = 500
    y1 = 500
    y2 = 500
    y = y0 + (y1 << m_shift) + (y2 << (2 * m_shift))

    assert (x0 - x1 + x2) < 0  # Cancellation makes x eval negative

    expected = x * y
    res_it = toom3_multiply_iterative(x, y, cutoff_bits=16)
    res_rec = toom3_multiply_recursive(x, y, cutoff_bits=16)

    assert res_it == expected
    assert res_rec == expected


def test_toom3_eligibility_and_k2_fallback() -> None:
    assert is_toom3_eligible(d_max=6, d_min=6) is True  # 6 limbs: m_limbs = 2
    assert (
        is_toom3_eligible(d_max=3, d_min=1) is False
    )  # Ineligible: d_min=1 -> m_max = 0 < 1

    # 4096 x 128 bits: d_max = 256, d_min = 8 -> m_min = 86 > m_max = 3 (Ineligible for 3 chunks)
    a = random.getrandbits(4096)
    b = random.getrandbits(128)

    st = KaratsubaStats()
    res = toom3_multiply_iterative(a, b, cutoff_bits=16, stats=st)
    assert res == a * b
    assert st.eval_nodes > 0
