"""Test populated-cache experiment isolation and observed provenance."""

import copy

from benchmarks.populated_cache import ARMS, Controller, run_case, setup_cache
from benchmarks.populated_cases import cases
from karatsuba import canonical_pair


def test_cache_clone_preserves_and_isolates_metadata() -> None:
    """Independent arms cannot mutate one another or their priming snapshot."""
    case = cases(2048, 17001)[0]
    cache, _elapsed = setup_cache(case, 128, Controller())
    clone = copy.deepcopy(cache)
    other = copy.deepcopy(cache)
    assert clone.entries_snapshot() == cache.entries_snapshot()
    assert clone.exec_probes == cache.exec_probes
    key, entry = clone.entries_snapshot()[0]
    clone.get(*key)
    assert entry.exec_hits != dict(other.entries_snapshot())[key].exec_hits
    clone.clear_entries()
    assert cache.entries_snapshot() == other.entries_snapshot()


def test_four_arms_provenance_and_nested_search() -> None:
    """Full search can find a genuine descendant unavailable at the root."""
    case = cases(4096, 17001)[-1]
    record = run_case(case, 128, 1, 17001, reverse=False)
    assert set(record["samples"]) == set(ARMS)
    obs = record["observations"]
    assert all(obs[arm]["call1_plan_probes"] == 0 for arm in ARMS[:4])
    assert obs["empty"]["plan_probes"] == 0
    assert obs["exact-only"]["plan_probes"] == 0
    assert obs["full"]["target_execution_hit"]
    assert not obs["root-only"]["target_execution_hit"]
    assert canonical_pair(abs(case.second[0]), abs(case.second[1])) != canonical_pair(
        abs(case.first[0]), abs(case.first[1])
    )
    assert any(item["depth"] > 1 for item in obs["full"]["decisions"])


def test_size_gate_preserves_nested_hit_and_skips_smaller_searches() -> None:
    case = cases(8192, 17001)[0]
    record = run_case(case, 128, 1, 17001, reverse=True, size_gate=True)
    obs = record["observations"]
    assert "root-only" not in obs
    assert obs["size-gate"]["target_execution_hit"]
    assert obs["size-gate"]["execution_hit_keys"] == obs["full"]["execution_hit_keys"]
    assert obs["size-gate"]["plan_probes"] < obs["full"]["plan_probes"]
