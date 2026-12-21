"""Verify cross-call fixtures and proof of cache provenance."""

import pytest

from benchmarks.cross_call import make_case, prove


@pytest.mark.parametrize("bits", [2048, 4096])
@pytest.mark.parametrize("cutoff", [128, 1024])
@pytest.mark.parametrize("label", ["low", "high", "off-center", "midpoint", "no-share"])
def test_priming_provenance(bits: int, cutoff: int, label: str) -> None:
    """Both calls are correct and every credited hit came from the first."""
    case = make_case(bits, label, 12501)
    proof = prove(case, cutoff)
    assert proof.first_keys
    assert proof.credited <= proof.first_keys
    if label in {"low", "high"} and (bits, cutoff) != (2048, 1024):
        assert proof.credited
    if label == "no-share":
        assert not proof.credited
