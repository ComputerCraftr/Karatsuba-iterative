"""Check audit inputs and bounded cache instrumentation."""

from benchmarks.compare import portable_command
from benchmarks.release_audit import (
    FifoCache,
    audit_cases,
    populate,
    root_widths,
    run_case,
    trap_case,
)
from karatsuba import adaptive_multiply_iterative


def test_traps_reconstruct_low_blocks() -> None:
    """Both asymmetric cases seed actual subranges."""
    for ratio in (2, 4):
        x, y, block = trap_case(2048, ratio, 42)
        width = max(64, (2048 // ratio * 3) // 8)
        assert block == (x & ((1 << width) - 1), y & ((1 << width) - 1))
        assert x.bit_length() == 2048
        assert y.bit_length() == 2048 // ratio


def test_saturated_cache_evicts_without_overflow() -> None:
    """Unrelated products fill the cache and subsequent work evicts entries."""
    cases = audit_cases(1024, 42, 8)
    assert len(cases[-2][3]) == 4
    _, x, y, pairs = cases[-1]
    cache = FifoCache(128, 8)
    populate(cache, pairs, direct=True)
    assert len(cache) == 8
    assert adaptive_multiply_iterative(x, y, cache) == x * y
    assert cache.peak <= cache.capacity
    assert cache.evictions > 0
    assert cache.exec_probes > 0


def test_signed_hits_and_observed_root_split() -> None:
    """Signed root and child cases use magnitude keys and reveal actual child widths."""
    x, y, block = trap_case(2048, 1, 42)
    exact = FifoCache(128, 128)
    populate(exact, [(x, y)])
    assert adaptive_multiply_iterative(-x, y, exact) == -x * y
    assert exact.exec_hits == 1
    cache = FifoCache(128, 128)
    populate(cache, [block])
    cache.trace = True
    assert adaptive_multiply_iterative(x, -y, cache) == -x * y
    assert root_widths(x, y, cache.visits)


def test_traps_keep_midpoint_and_reuse_real_half() -> None:

    for name, x, y, pairs in audit_cases(2048, 42, 64) + audit_cases(8192, 42, 64):
        if name not in {"warm-2to1-trap", "warm-4to1-trap", "warm-nonroot-signed"}:
            continue
        for cutoff in (128, 1024):
            record = run_case("adaptive", x, y, pairs, cutoff, 64, 1)
            assert x * y < 0
            if y.bit_length() <= cutoff:
                assert record["root_split"] is None
                continue
            assert record["root_split"] == (2, y.bit_length() // 2)
            if name == "warm-nonroot-signed":
                assert record["exec_hits"] > 0


def test_portable_command() -> None:
    expected = ["benchmarks/compare.py", "--runs", "9"]
    args = ["scratch/driver.py", "--runs", "9"]
    assert portable_command([*args, "--output", "scratch/out.json"]) == [
        *expected,
        "--output",
        "out.json",
    ]
    assert portable_command([*args, "--output=scratch/out.json"]) == [
        *expected,
        "--output=out.json",
    ]
