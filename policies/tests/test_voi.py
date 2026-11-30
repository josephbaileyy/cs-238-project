"""Tests for the value-of-information analysis (policies/voi.py, policies/voi_models.py).
No model calls. AI-generated (Claude).

Run: ~/.cache/cs238/venvs/harness/bin/python -m pytest policies/tests/test_voi.py -q

The full analysis takes about a minute, so the run-data tests recompute the oracles for every
dataset and the whole pipeline for the two held-out sets (each fitted once on its dev set),
and check the committed results/voi/results.json for the rest.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from statistics import mean

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from policies import pomdp, progress, voi  # noqa: E402
from policies import voi_models as vm  # noqa: E402
from policies.baselines import Observation  # noqa: E402

HAVE_RUNS = all((REPO / "runs" / d).is_dir() for d in ("stage2-issues", "heldout-issues", "swepro-hard",
                                                       "swepro-hard2", "swepro-heldout"))
needs_runs = pytest.mark.skipif(not HAVE_RUNS, reason="committed run data not present")
COMMITTED = REPO / "results" / "voi" / "results.json"
needs_results = pytest.mark.skipif(not COMMITTED.exists(), reason="results/voi not generated")
SETS_OF = {"continue": ("all", "recovery", "stop"), "stop": ("all", "stop"), "reset_context": ("all", "recovery"),
           "restart": ("all", "recovery"), "restart_full": ("all", "recovery")}


def P(action, ys, costs, i=0, last=False):
    first = i == 0
    return vm.Plan(i, "cp10" if first else "cp20", action, first, last, list(ys), list(costs))


def random_plans(rng: random.Random) -> list[vm.Plan]:
    """One episode's plans: stop (one outcome) and up to 8 three-repeat plans, continue at the last point."""
    ps = [P("stop", [rng.random() < 0.5], [rng.uniform(0, 0.01)]),
          P("continue", [rng.random() < 0.6 for _ in range(3)], [rng.uniform(0.01, 0.03) for _ in range(3)], 1, True)]
    for _ in range(rng.randint(0, 7)):
        a = rng.choice(("reset_context", "restart", "restart_full", "stop"))
        i = rng.randint(0, 1)
        if a == "stop":
            ps.append(P(a, [rng.random() < 0.5], [rng.uniform(0, 0.02)], i, i == 1))
        else:
            ps.append(P(a, [rng.random() < 0.5 for _ in range(3)], [rng.uniform(0.005, 0.04) for _ in range(3)], i, i == 1))
    return ps


# --- oracles on hand-built plans --------------------------------------------------------------

def test_cross_fit_never_exceeds_in_sample_on_random_plans():
    """The theorem in voi_models.oracle_cross_fit, on 3,000 random episodes, every set and lambda."""
    rng = random.Random(238)
    for _ in range(3000):
        ps = random_plans(rng)
        for s in voi.SETS:
            for lam in voi.LAMBDAS:
                ins = vm.oracle_in_sample(ps, lam, s).r(lam)
                assert vm.oracle_cross_fit(ps, lam, s)["value"] <= ins + 1e-12
                assert ins <= vm.oracle_in_sample(ps, lam, "all").r(lam) + 1e-12


def test_cross_fit_scores_on_the_held_out_repeat():
    cont = P("continue", (0, 0, 0), (0.02, 0.02, 0.02), 1, True)
    lucky = P("reset_context", (1, 0, 0), (0.01, 0.01, 0.01))
    stop = P("stop", (0,), (0.0,))
    assert vm.oracle_in_sample([cont, lucky, stop], 0.0).r(0.0) == pytest.approx(1 / 3)
    assert vm.oracle_cross_fit([cont, lucky, stop], 0.0)["value"] == pytest.approx(0.0)   # never chosen where its 1 is held out
    # with cost: the selection uses the other repeats' costs and the score the held-out repeat's
    a = P("restart", (1, 1, 1), (0.01, 0.02, 0.03))
    cf = vm.oracle_cross_fit([cont, a, stop], 10.0)
    assert cf["value"] == pytest.approx(1 - 10 * 0.02) and cf["picks"] == ["restart@cp10"] * 3


def test_action_sets():
    cont_first = P("continue", (1, 1, 1), (0.01,) * 3, 0, False)      # not a terminal plan
    cont = P("continue", (1, 1, 1), (0.01,) * 3, 1, True)
    stop, reset = P("stop", (1,), (0.0,)), P("reset_context", (1, 1, 1), (0.01,) * 3)
    assert not any(vm.plan_in_set(cont_first, s) for s in voi.SETS)
    assert all(vm.plan_in_set(cont, s) for s in voi.SETS)
    assert vm.plan_in_set(stop, "stop") and not vm.plan_in_set(stop, "recovery")
    assert vm.plan_in_set(reset, "recovery") and not vm.plan_in_set(reset, "stop")
    assert vm.set_actions(("continue", "reset_context", "rollback", "restart", "stop", "restart_full"), "stop") == ("continue", "stop")
    for b, sets in voi.BASELINE_SET.items():
        assert "all" in sets, b


def test_paired_ci_matches_pomdp_paired_bootstrap():
    rng = random.Random(1)
    a = {f"t{i}": {"success_fixed": rng.random(), "cost_usd": rng.uniform(0, 0.03)} for i in range(24)}
    b = {t: {"success_fixed": rng.random(), "cost_usd": rng.uniform(0, 0.03)} for t in a}
    for lam in (0.0, 10.0):
        mine = voi.paired_ci(voi.rewards({t: [v["success_fixed"], v["cost_usd"]] for t, v in a.items()}, lam),
                             voi.rewards({t: [v["success_fixed"], v["cost_usd"]] for t, v in b.items()}, lam))
        ref = pomdp.paired_bootstrap(a, b, lam, n=voi.N_BOOT, seed=voi.SEED)
        assert mine == pytest.approx(ref, abs=1e-12)


# --- policies -----------------------------------------------------------------------------------

def _obs(label, step, history=()):
    return Observation(label=label, kind="fixed", step=step, steps_left=30 - step, is_last=step >= 20, submitted=False,
                       visible_pass=False, visible_failed=1, tokens_so_far=0, history=history)


def test_true_state_policy_acts_on_the_state():
    S = progress.STATES
    succ = {(s, a, f): (1.0 if s == "done" else 0.0) if a == "stop" else (0.9 if s == "done" else 0.3)
            for s in S for a in ("continue", "stop") for f in (True, False)}
    model = progress.Model(("continue", "stop"), (), {s: 0.25 for s in S}, {}, {s: {t: float(s == t) for t in S} for s in S},
                           succ, {(a, f): (0.0 if a == "stop" else 0.01) for a in ("continue", "stop") for f in (True, False)}, 0.01)
    # lambda 10: at a done point stop (1.0) beats continuing (0.9 - 0.2); elsewhere continue
    assert vm.TrueStatePolicy(model, 10.0, {"cp10": "done"}).act(_obs("cp10", 10)) == "stop"
    assert vm.TrueStatePolicy(model, 10.0, {"cp10": "none"}).act(_obs("cp10", 10)) == "continue"
    # at the last point, not done: continue (0.3 - 0.1) beats stop (0)
    assert vm.TrueStatePolicy(model, 10.0, {"cp20": "partial"}).act(_obs("cp20", 20, (False,))) == "continue"
    assert vm.StopAtDone({"cp10": "partial", "cp20": "done"}).act(_obs("cp20", 20, (False,))) == "stop"


def test_state_map_is_the_in_sample_best_map():
    def pt(i, state, last):
        return vm.Pt("t", f"cp{10 * (i + 1)}", i, i == 0, last, {}, state)
    # two tasks with the same state history (partial -> partial); continue then reset is best on the sum
    items = []
    for ys_reset in ((1, 1, 1), (0, 0, 1)):
        pts = [pt(0, "partial", False), pt(1, "partial", True)]
        ps = [P("stop", (0,), (0.0,)), P("reset_context", (0, 0, 0), (0.01,) * 3),
              P("continue", (0, 0, 0), (0.02,) * 3, 1, True), P("reset_context", ys_reset, (0.02,) * 3, 1, True),
              P("stop", (0,), (0.01,), 1, True)]
        items.append((pts, ps))
    m1, m2 = vm.fit_map(items, vm.state_key, 0.0, "all")
    assert m2[(vm.state_key(items[0][0][0]), vm.state_key(items[0][0][1]))] == "reset_context"
    assert m1[vm.state_key(items[0][0][0])] == "continue"
    # stop-only set: nothing passes, so the tie goes to continue (least intervention)
    m1, m2 = vm.fit_map(items, vm.state_key, 0.0, "stop")
    assert set(m2.values()) == {"continue"} and set(m1.values()) == {"continue"}


def test_ridge_and_solver():
    x = vm.solve([[4.0, 1.0, 0.0], [1.0, 3.0, 1.0], [0.0, 1.0, 2.0]], [1.0, 2.0, 3.0])
    assert [4 * x[0] + x[1], x[0] + 3 * x[1] + x[2], x[1] + 2 * x[2]] == pytest.approx([1.0, 2.0, 3.0])
    X = [[float(i), float(i % 3)] for i in range(30)]
    y = [2 * a - b + 1 for a, b in X]
    r = vm.Ridge(X, y, alpha=1e-9)
    assert r([7.0, 2.0]) == pytest.approx(2 * 7 - 2 + 1, abs=1e-6)


# --- detection and the threshold ------------------------------------------------------------

def test_auc():
    assert voi.auc([0.9, 0.8, 0.1], [True, True, False]) == 1.0
    assert voi.auc([0.5, 0.5], [True, False]) == 0.5
    assert voi.auc([0.1, 0.9], [True, False]) == 0.0
    assert voi.auc([0.1, 0.2], [True, True]) is None
    rows = [{"task": f"t{i}", "s": i / 10, "y": i >= 5} for i in range(10)]
    a = voi.auc_ci(rows, "s", "y")
    assert a["auc"] == 1.0 and a["ci"] == [1.0, 1.0] and (a["positives"], a["points"]) == (5, 10)


def test_threshold_formula():
    def row(done, ac, rem, post):
        p = vm.Pt("t", "cp10", 0, True, False, {"visible": "True", "check": "passed"}, "done" if done else "none")
        return {"pt": p, "done": done, "ac_success": ac, "remaining": rem, "unsubmitted": True, "loo_done": post}
    # s_D = 1, s_N = 0.5, c = 0.01: p* = (0.5 - 0.01 lambda) / 0.5
    rows = [row(True, 1.0, 0.01, 0.9), row(False, 0.5, 0.01, 0.7), row(False, 0.5, 0.01, 0.2)]
    t = voi.threshold_section(rows)
    assert (t["s_D"], t["s_N"], t["mean_remaining_usd"]) == (1.0, 0.5, pytest.approx(0.01))
    assert t["by_lambda"]["0.0"]["p_star"] == 1.0
    assert t["by_lambda"]["10.0"]["p_star"] == pytest.approx(0.8)
    assert t["by_lambda"]["10.0"]["above"] == 1 and t["by_lambda"]["10.0"]["above_done"] == 1
    assert t["by_lambda"]["30.0"]["p_star"] == pytest.approx(0.4)
    assert t["by_lambda"]["100.0"]["p_star"] == 0.0 and t["by_lambda"]["100.0"]["above"] == 3
    # stop-at-done comparison: stopping beats continuing exactly when P(done) >= p*
    for lam, ps in ((10.0, 0.85), (10.0, 0.75), (30.0, 0.45)):
        stop, cont = ps, ps * 1.0 + (1 - ps) * 0.5 - lam * 0.01
        assert (stop >= cont) == (ps >= t["by_lambda"][str(lam)]["p_star"])


# --- on the committed run data --------------------------------------------------------------------

@needs_runs
@pytest.mark.parametrize("name", voi.DATASETS)
def test_oracles_on_run_data(name):
    """In-sample oracle = policies.pomdp.oracle task by task; cross-fit <= in-sample; restricted <= all."""
    orc = voi.oracles(name)
    d = voi.data(name)
    for lam in voi.LAMBDAS:
        L = str(lam)
        ref = pomdp.oracle(d["episodes"], lam, d["actions"])["per_task"]
        ins_all = voi.rewards(orc["all"][L]["in_sample"], lam)
        for t, v in ref.items():
            assert ins_all[t] == pytest.approx(v["success_fixed"] - lam * v["cost_usd"], abs=1e-12)
        for s in voi.SETS:
            ins = voi.rewards(orc[s][L]["in_sample"], lam)
            for t in ins:
                assert orc[s][L]["cross_fit"][t] <= ins[t] + 1e-12, (s, L, t)
                assert ins[t] <= ins_all[t] + 1e-12, (s, L, t)


@pytest.fixture(scope="module")
def heldout_run():
    return voi.run(names=("nov25-heldout", "swepro-heldout"))     # raises if any reproduction check fails


@needs_runs
def test_reproduces_the_committed_reports(heldout_run):
    for name, r in heldout_run["datasets"].items():
        assert r["reproduction"]["errors"] == [] and r["reproduction"]["checked"] > 100, name
        # the numbers quoted in README / progress reports
    ac = {n: heldout_run["datasets"][n]["bound"]["all"]["0.0"]["AC"] for n in heldout_run["datasets"]}
    assert f"{ac['nov25-heldout']:.3f}" == "0.111" and f"{ac['swepro-heldout']:.3f}" == "0.800"


@needs_runs
@needs_results
def test_committed_results_are_current(heldout_run):
    """The committed results.json has the numbers a fresh run gives (held-out sets) and no reproduction errors."""
    res = json.loads(COMMITTED.read_text())
    for name, fresh in heldout_run["datasets"].items():
        fresh = json.loads(voi.dumps(fresh))
        for k in ("bound", "voi", "detect", "oracles"):
            assert res["datasets"][name][k] == fresh[k], (name, k)
    for name in voi.DATASETS:
        rep = res["datasets"][name]["reproduction"]
        assert rep["errors"] == [] and rep["checked"] > 100, name


def _bound_holds(res: dict) -> int:
    """Every tested policy scores at most the in-sample oracle of its action set, on every task. Returns #checks."""
    n = 0
    for name, r in res["datasets"].items():
        for L in map(str, voi.LAMBDAS):
            lam = float(L)
            for s in voi.SETS:
                ins = voi.rewards(r["oracles"][s][L]["in_sample"], lam)
                for t in ins:
                    assert r["oracles"][s][L]["cross_fit"][t] <= ins[t] + 1e-12, (name, s, L, t)
                for pn, p in r["policies"].items():
                    if s not in p["set"]:
                        continue
                    used = {k.split("@")[0] for k in p["by_lambda"][L]["choices"]}
                    assert all(s in SETS_OF.get(a, ("all", "recovery")) for a in used), (name, pn, s, used)
                    for t, v in voi.rewards(p["by_lambda"][L]["per_task"], lam).items():
                        assert v <= ins[t] + 1e-12, (name, pn, s, L, t)
                        n += 1
    return n


@needs_runs
def test_bound_holds_for_every_tested_policy_fresh(heldout_run):
    assert _bound_holds(heldout_run) > 1000


@needs_results
def test_bound_holds_for_every_tested_policy_committed():
    res = json.loads(COMMITTED.read_text())
    assert set(res["datasets"]) == set(voi.DATASETS)
    assert _bound_holds(res) > 10000
    # every policy family is present for every dataset and lambda
    for r in res["datasets"].values():
        names = set(r["policies"])
        assert set(voi.OBSERVABLE) <= names and set(voi.PERFECT) <= names and set(voi.CAPS) <= names


@needs_results
def test_report_is_rendered_from_results():
    res = json.loads(COMMITTED.read_text())
    text = voi.render(res)
    assert "AI-generated (Claude)" in text.split("\n## ", 1)[0] and "no model calls" in text.split("\n## ", 1)[0]
    assert voi.COMMAND in text
    assert (REPO / "results" / "voi" / "REPORT.md").read_text() == text
    # the headline quotes the section 2 numbers
    for name, r in res["datasets"].items():
        v = r["voi"]["stop"][str(voi.HEADLINE_LAMBDA)]["true_state"]
        assert voi.ci3(v) in text, name


@needs_results
def test_share_is_only_reported_for_a_clear_perfect_state_gain():
    res = json.loads(COMMITTED.read_text())
    for r in res["datasets"].values():
        for s in voi.SETS:
            for v in r["voi"][s].values():
                ts = v["true_state"]
                clear = ts["value"] >= voi.SHARE_MIN and ts["ci"][0] > 0
                assert (v["share_captured"] is not None) == clear
                assert (v["share_captured_by_best_baseline"] is not None) == clear
                if clear:
                    assert v["share_captured"] == pytest.approx(v["best_observable"]["value"] / ts["value"])
                    assert v["share_captured_by_best_baseline"] == pytest.approx(v["best_baseline"]["value"] / ts["value"])
                    # the best observable policy includes the baselines, so it captures at least as much
                    assert v["share_captured"] >= v["share_captured_by_best_baseline"] - 1e-12
