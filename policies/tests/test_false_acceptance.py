"""Tests for the false-acceptance / flag analysis (policies/false_acceptance.py). No model calls.
AI-generated (Claude).

Run: ~/.cache/cs238/venvs/harness/bin/python -m pytest policies/tests/test_false_acceptance.py -q
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from statistics import mean

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from policies import false_acceptance as fa  # noqa: E402
from policies import headroom, progress  # noqa: E402
from policies.baselines import AlwaysContinue, FixedAction  # noqa: E402
from policies.evaluate import Episode  # noqa: E402
from policies.tests.test_policies import write_episode  # noqa: E402

ACTIONS = ("continue", "reset_context", "rollback", "restart", "stop")
HAVE_RUNS = all((REPO / "runs" / d).is_dir() for d in ("stage2-issues", "heldout-issues", "swepro-hard",
                                                       "swepro-hard2", "swepro-heldout"))
needs_runs = pytest.mark.skipif(not HAVE_RUNS, reason="committed run data not present")


@pytest.fixture
def episode(tmp_path):
    return Episode.load(write_episode(tmp_path / "run"))


# --- hand-built episode ---------------------------------------------------------------------------------

def test_flag_never_rolls_out(episode, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("flag must not look up a branch")
    monkeypatch.setattr(fa, "rollout", boom)
    r = fa.play(fa.AlwaysFlag(), episode)
    assert r["action"] == fa.FLAG and r["decision_point"] == "cp10"
    assert r["success_fixed"] == 0 and r["fa"] == 0 and r["flagged"] == 1
    assert r["cost_usd"] == pytest.approx(0.010) and r["tokens"] == 1000   # base steps 1-10 only


def test_flag_at_the_last_point_costs_the_prefix_only(episode):
    rule = fa.FlagRule("x", lambda s: True, {"cp10": {}, "cp20": {}})
    r = fa.play(rule, episode)
    assert r["action"] == fa.FLAG and r["decision_point"] == "cp20" and r["cost_usd"] == pytest.approx(0.020)


def test_accept_is_scored_by_evaluate_rollout(episode):
    r = fa.play(AlwaysContinue(), episode)          # continue@cp20: 1, 0 -> S 0.5, cost 0.030
    assert r["success_fixed"] == pytest.approx(0.5) and r["fa"] == pytest.approx(0.5) and r["flagged"] == 0
    assert r["cost_usd"] == pytest.approx(0.030)
    pt = fa.per_task([r])
    assert fa.reward(pt, 0, 0)["t1"] == pytest.approx(0.5)
    assert fa.reward(pt, 1, 0)["t1"] == pytest.approx(0.0)           # 0.5 - 1 * 0.5
    assert fa.reward(pt, 4, 10)["t1"] == pytest.approx(0.5 - 2 - 0.3)


def test_oracle_in_sample_and_cross_fit(episode):
    ps = fa.plans(episode, ACTIONS)
    assert {p.name for p in ps if p.flag} == {"flag@cp10", "flag@cp20"}
    # c = 0: reset_context@cp10 (1, 1) is best; the flag plans never win
    v, name = fa.oracle_in_sample(ps, 0, 0)
    assert v == pytest.approx(1.0) and name == "reset_context@cp10"
    # every policy's reward <= the in-sample oracle, for any c, lambda
    for c in fa.CS:
        for lam in fa.LAMBDAS:
            best, _ = fa.oracle_in_sample(ps, c, lam)
            for pol in [AlwaysContinue(), FixedAction("stop"), FixedAction("restart"), fa.AlwaysFlag()]:
                r = fa.reward(fa.per_task([fa.play(pol, episode)]), c, lam)["t1"]
                assert r <= best + 1e-12
            assert fa.oracle_cross_fit(ps, c, lam) <= best + 1e-12


def test_flag_beats_a_coin_flip_fix_only_when_c_is_large(episode):
    # restart@cp10 succeeds on 1 of 2 repeats; cheap. With only it and flag: accept iff (1+c)/2 - c > 0.
    ps = [p for p in fa.plans(episode, ACTIONS) if p.name in ("restart@cp10", "flag@cp10")]
    assert fa.oracle_in_sample(ps, 0.5, 0)[1] == "restart@cp10"
    assert fa.oracle_in_sample(ps, 2.0, 0)[1] == "flag@cp10"


def test_gate_record_arithmetic(episode):
    ac = fa.play(AlwaysContinue(), episode)
    ends = [{"y": 1.0, "check": "passed", "visible": True, "submitted": True},
            {"y": 0.0, "check": "failed", "visible": True, "submitted": True}]
    r = fa.gate_record(episode, ac, ends, fa.GATES["G1 gate-check"])
    assert (r["success_fixed"], r["fa"], r["flagged"]) == (0.5, 0.0, 0.5)    # flags exactly the failing repeat
    assert r["cost_usd"] == ac["cost_usd"]                                   # paid for before the gate
    r = fa.gate_record(episode, ac, ends, fa.GATES["G3 gate-submitted"])
    assert (r["success_fixed"], r["fa"], r["flagged"], r["fa_visible"]) == (0.5, 0.5, 0.0, 0.5)


# --- the POMDP with flag -----------------------------------------------------------------------------------

def _model(p_done: float, actions=("continue", "stop")) -> progress.Model:
    S = progress.STATES
    prior = {s: (p_done if s == "done" else (1 - p_done) / 3) for s in S}
    success = {(s, a, f): float(s == "done") for s in S for a in actions for f in (True, False)}
    cost = {(a, f): 0.0 for a in actions for f in (True, False)}
    T = {s: {s2: float(s == s2) for s2 in S} for s in S}
    return progress.Model(actions, (), prior, {}, T, success, cost, 0.0)


@pytest.mark.parametrize("c", fa.CS)
@pytest.mark.parametrize("p", [0.05, 0.2, 0.3, 0.45, 0.55, 0.7, 0.75, 0.85, 0.95])
def test_flag_is_optimal_below_the_threshold(c, p):
    """At the last point, lambda = 0: flag iff P(pass) < c / (1 + c)."""
    m = fa.FlagModel.of(_model(p), c)
    q = m.q_values(m.prior, first=False, last=True, lam=0.0)
    best = max(q.values())
    choice = next(a for a in fa.FLAG_PREFERENCE if a in q and q[a] >= best - 1e-9)
    assert (choice == fa.FLAG) == (p < c / (1 + c))


@pytest.mark.parametrize("method", ["exact", "qmdp"])
def test_c0_flag_model_matches_progress_model(method):
    base = _model(0.4, ACTIONS)
    m = fa.FlagModel.of(base, 0.0)
    for first, last in ((True, False), (False, True), (True, True)):
        for lam in (0.0, 10.0):
            q0 = base.q_values(base.prior, first, last, lam, method)
            q1 = m.q_values(m.prior, first, last, lam, method)
            assert all(q1[a] == pytest.approx(q0[a]) for a in q0)
            assert q1[fa.FLAG] == 0.0 and max(q0.values()) > 0      # flag never strictly best at c = 0


def test_pooled_bootstrap_requires_matching_pro_tasks():
    d = {"swepro-hard": {"a": 1.0, "b": 0.0}, "swepro-hard2": {"a": 1.0, "c": 0.0}, "nov25-dev": {"x": 0.0}}
    with pytest.raises(AssertionError):
        fa.pooled(d, fa.DEV)
    d["swepro-hard2"] = {"a": 1.0, "b": 0.0}
    r = fa.pooled(d, fa.DEV)
    assert r["diff"] == pytest.approx((0 + 0.5 + 0.5) / 3)


# --- committed run data --------------------------------------------------------------------------------------

@needs_runs
@pytest.mark.parametrize("name", list(headroom.DATASETS))
def test_c0_reproduces_progress_reports(name):
    """At c = 0, always-continue and the in-sample oracle equal results/progress/<name>/results.json."""
    ds = headroom.dataset(name)
    rep = json.loads((REPO / "results" / "progress" / name / "results.json").read_text())
    ac = fa.per_task([fa.play(AlwaysContinue(), e) for e in ds["episodes"]])
    ps = {e.task_id: fa.plans(e, ds["actions"]) for e in ds["episodes"]}
    for lam in fa.LAMBDAS:
        L = str(lam)
        assert mean(fa.reward(ac, 0, lam).values()) == pytest.approx(
            rep["sweep"][L]["baselines"]["always-continue"]["reward"][L], abs=1e-12)
        assert mean(fa.oracle_in_sample(p, 0, lam)[0] for p in ps.values()) == pytest.approx(
            rep["sweep"][L]["oracle"]["reward"][L], abs=1e-12)


@needs_runs
def test_c0_pomdp_flag_reproduces_progress_exact_and_oracle_dominates():
    """On SWE-bench Pro 4k: POMDP+flag at c = 0 equals progress-exact/qmdp (leave-one-task-out), and the
    in-sample oracle is >= every decision-point policy on every task at every (c, lambda)."""
    name = "swepro-hard"
    ds = fa.load(name)
    rep = json.loads((REPO / "results" / "progress" / name / "results.json").read_text())
    fits = fa.pomdp_fits(ds, None)
    for lam in fa.LAMBDAS:
        L = str(lam)
        for method in ("exact", "qmdp"):
            pt, ch = fa.play_pomdp(ds, fits, 0.0, lam, method)
            assert not any(k.startswith(fa.FLAG) for k in ch)
            assert mean(fa.reward(pt, 0, lam).values()) == pytest.approx(
                rep["sweep"][L][f"progress-{method}"]["summary"]["reward"][L], abs=1e-12)
    fx = fa.fixed_policies(ds)
    ps = {e.task_id: fa.plans(e, ds["actions"]) for e in ds["episodes"]}
    for c in fa.CS:
        for lam in fa.LAMBDAS:
            orc = {t: fa.oracle_in_sample(p, c, lam)[0] for t, p in ps.items()}
            pols = {**fx["baselines"], **{n: v for n, v in fx["rules"].items() if not n.startswith("G")}}
            pols["pomdp"] = fa.play_pomdp(ds, fits, c, lam, "exact")[0]
            for n, pt in pols.items():
                r = fa.reward(pt, c, lam)
                assert all(r[t] <= orc[t] + 1e-12 for t in r), (n, c, lam)
