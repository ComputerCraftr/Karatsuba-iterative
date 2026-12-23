"""Check stream fixtures independently of any saved calibration files."""

from benchmarks.stream_matrix import cases, measured_bytes
from karatsuba import MemoCache


def test_stream_provenance() -> None:
    matrix = cases(17001)
    assert [case.name[0] for case in matrix] == list("ABCDEFGHIJ")
    previous, hot, switch, factors = matrix[6:]
    for (x, y), (p, _) in zip(previous.pairs[::2], previous.pairs[1::2], strict=True):
        assert p == x * y
    mask = (1 << 1376) - 1
    for case in (hot, switch):
        keys = [(x & mask, y & mask) for x, y in case.pairs]
        assert keys[:6] == case.prime * 2
        assert set(keys[6:]).isdisjoint(case.prime) == (case is switch)
    scalar = factors.prime[0][0]
    assert all(x % scalar == y % scalar == 0 for x, y in factors.pairs)


def test_table_size_tracks_clear_and_duplicate_inserts() -> None:
    cache = MemoCache()
    empty = measured_bytes(cache)
    cache.insert(123, 456, 123 * 456, 7)
    initial = measured_bytes(cache)
    assert initial > empty
    cache.insert(-456, 123, -456 * 123, 7)
    assert measured_bytes(cache) == initial
    cache.clear_entries()
    assert measured_bytes(cache) == empty
