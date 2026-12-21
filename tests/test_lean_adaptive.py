"""Validate benchmark provenance and the unchanged iterative baseline."""

import pytest

from benchmarks.lean_adaptive import ARMS, proof
from benchmarks.matched_cases import cases


@pytest.mark.parametrize("bits", [4096, 8192])
@pytest.mark.parametrize("cutoff", [128, 1024])
def test_nested_execution_matches_iterative(bits: int, cutoff: int) -> None:
    """Only a low enough floor permits the exact off-center hit."""
    case = next(c for c in cases(bits, 17001) if c.label == "descendant")
    recursive = proof(case, cutoff, "recursive")
    iterative = proof(case, cutoff, "iterative")
    assert recursive["target_execution_hit"] == (bits == 8192 or cutoff == 128)
    for field in ("first_keys", "execution_keys", "plan_keys"):
        assert recursive[field] == iterative[field]
    for left, right in zip(recursive["calls"], iterative["calls"], strict=True):
        assert left["retained_bytes"] == right["retained_bytes"]
        assert left["public_stats"]["split_counts"] == right["public_stats"]["split_counts"]
        assert left["public_stats"]["max_frame_stack_size"] == 0


@pytest.mark.parametrize("arm", ARMS)
@pytest.mark.parametrize("cutoff", [128, 1024])
def test_proof_uses_no_stats_cache(arm: str, cutoff: int) -> None:
    """Stats and no-stats paths agree in cache entries, probes and hits."""
    case = cases(2048, 17001)[0]
    result = proof(case, cutoff, arm)
    assert result["metadata_equal"]
    assert len(result["calls"]) == 2
    assert all(key in result["first_keys"] for key in result["execution_keys"])
    assert all(key in result["first_keys"] for key in result["plan_keys"])
