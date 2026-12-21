"""Verify cross-call fixtures and proof of cache provenance."""

import pytest

from benchmarks.cross_call import make_case, prove
from benchmarks.cross_call_policies import multiply
from karatsuba import MemoCache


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


@pytest.mark.parametrize(
    "policy",
    [
        "shallow",
        "read-only",
        "write-only",
        "neither",
        "lean-handoff",
        "write-then-read",
        "loop-default",
    ],
)
def test_experimental_policies(policy: str) -> None:
    """Each benchmark policy preserves signed results on both calls."""
    case = make_case(2048, "low", 12501)
    cache = MemoCache(cutoff_bits=128)
    assert multiply(policy, *case.first, cache) == case.first[0] * case.first[1]
    assert multiply(policy, *case.second, cache, second=True) == case.second[0] * case.second[1]


def test_write_only_and_neither_skip_planner_probes() -> None:
    """Cached prior work cannot trigger planner probes in disabled-read modes."""
    case = make_case(2048, "low", 12501)
    for policy in ("write-only", "neither"):
        cache = MemoCache(cutoff_bits=128)
        multiply("adaptive", *case.first, cache)
        cache.reset_metrics()
        assert multiply(policy, *case.second, cache) == case.second[0] * case.second[1]
        assert cache.plan_probes == 0
