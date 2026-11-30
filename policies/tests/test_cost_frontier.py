"""Tests for policies/cost_frontier.py. No model calls. AI-assisted (Claude).

Run: ~/.cache/cs238/venvs/harness/bin/python -m pytest policies/tests/test_cost_frontier.py -q
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from policies import cost_frontier as cf  # noqa: E402
from policies.baselines import AlwaysContinue  # noqa: E402
from policies.evaluate import Episode, evaluate  # noqa: E402

DATA = all((REPO / "results/progress" / n / "results.json").exists() for n in cf.DATASETS)


def _report_ac(name: str) -> dict:
    return json.loads((REPO / "results/progress" / name / "results.json").read_text())["sweep"]["0.0"]["baselines"]["always-continue"]


@pytest.mark.skipif(not DATA, reason="no progress reports")
@pytest.mark.parametrize("name", cf.DATASETS)
def test_always_continue_matches_progress_reports(name):
    """Always-continue success and cost, recomputed from the runs the report names, equal the report at lambda 0."""
    spec = cf.dataset_spec(name)
    if not cf._dirs(spec["test"]):
        pytest.skip("run data not present")
    eps = cf.load(spec["test"])[0] if spec["loto"] else [Episode.load(d) for d in cf._dirs(spec["test"])]
    got = evaluate([AlwaysContinue()], eps)["always-continue"]["summary"]
    want = _report_ac(name)
    assert got["success_fixed"] == pytest.approx(want["success_fixed"], abs=1e-12)
    assert got["cost_usd"] == pytest.approx(want["cost_usd"], rel=1e-12)
    # the stopper's own always-continue (never-stop rule) gives the same numbers
    tables = cf.tables_for(spec["test"], None if spec["loto"] else spec["train"])
    s, c = cf.rule_stats(None, tables)
    assert s == pytest.approx(want["success_fixed"], abs=1e-12) and c == pytest.approx(want["cost_usd"], rel=1e-12)


@pytest.mark.skipif(not (REPO / "results/cost_frontier/results.json").exists(), reason="not generated")
def test_committed_results_match_progress_reports():
    res = json.loads((REPO / "results/cost_frontier/results.json").read_text())
    for name in cf.DATASETS:
        ac, want = res[name]["baselines"]["always-continue"], _report_ac(name)
        assert ac["success_fixed"] == pytest.approx(want["success_fixed"], abs=1e-12)
        assert ac["cost_usd"] == pytest.approx(want["cost_usd"], rel=1e-12)
        assert res[name]["termination_lag"]["ac_cost_per_task"] == pytest.approx(want["cost_usd"], rel=1e-12)


def test_oracle_and_frontier_on_toy_candidates():
    # one task: cheap fail, expensive success. Breakpoint at lambda = 1 / (0.03 - 0.01) = 50.
    cands = [[{"label": "cp10", "action": "stop", "s": 0.0, "c": 0.01},
              {"label": "cp20", "action": "continue", "s": 1.0, "c": 0.03}]]
    assert cf.oracle_at(cands, 0.0)[:2] == (1.0, 0.03)
    assert cf.oracle_at(cands, 49.0)[:2] == (1.0, 0.03)
    assert cf.oracle_at(cands, 51.0)[:2] == (0.0, 0.01)
    fr = cf.oracle_frontier(cands)
    assert [(p["success"], p["cost_usd"]) for p in fr] == [(0.0, 0.01), (1.0, 0.03)]
    assert fr[0]["lambda_min"] == pytest.approx(50.0)


def test_rule_conditions_use_only_runtime_signals():
    o = {"submitted": True, "visible": "no_tests", "check": "none", "momentum": "idle"}
    assert cf.holds(("yes", "pass_or_no_tests", "not_failed", "idle", "any"), o, last=False)
    assert not cf.holds(("yes", "pass", "any", "any", "any"), o, last=True)
    assert not cf.holds(("any", "any", "any", "any", "last_only"), o, last=False)
    assert cf.rule_family()[0] is None and len(cf.rule_family()) == 1 + 2 * 3 * 3 * 3 * 2
