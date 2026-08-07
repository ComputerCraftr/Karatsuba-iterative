import random

import karatsuba


def test_split_correctness_and_parity() -> None:
    random.seed(42)
    for bit_len in [32, 64, 128, 256, 512, 1024, 2048, 4096]:
        a = random.getrandbits(bit_len)
        b = random.getrandbits(bit_len)

        res_mask = karatsuba.karatsuba_split_inputs(a, b)
        res_sub = karatsuba.karatsuba_split_inputs_shift_subtract(a, b)

        assert res_mask == res_sub

        _m_shift, m2_shift, high1, low1, high2, low2 = res_mask
        # Reconstruct inputs
        assert (high1 << m2_shift) + low1 == a
        assert (high2 << m2_shift) + low2 == b
