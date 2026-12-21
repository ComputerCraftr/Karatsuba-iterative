"""Validate benchmark provenance and the unchanged iterative baseline."""

import ast
import subprocess
from pathlib import Path

import pytest

from benchmarks.lean_adaptive import ARMS, proof
from benchmarks.matched_cases import cases


def test_iterative_baseline_unchanged() -> None:
    """The benchmark's iterative path still matches revision 851d768."""
    original = subprocess.check_output(
        ["git", "show", "851d768:karatsuba/adaptive_multiply.py"],  # noqa: S607
        text=True,
    )
    current = Path("karatsuba/adaptive_multiply.py").read_text(encoding="utf-8")

    def functions(source: str) -> dict[str, str]:
        return {
            node.name: ast.dump(node, include_attributes=False)
            for node in ast.parse(source).body
            if isinstance(node, ast.FunctionDef)
        }

    old, new = functions(original), functions(current)
    for name in ("_combine", "_schedule", "adaptive_multiply_iterative"):
        assert old[name] == new[name]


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
