"""Tests for the fitted POMDP controller (issues #11, #12). No model calls.

Run: ~/.cache/cs238/venvs/harness/bin/python -m pytest policies/tests -q
"""

from __future__ import annotations

import glob
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from policies import pomdp  # noqa: E402
from policies.baselines import Observation  # noqa: E402
from policies.evaluate import Episode, rollout  # noqa: E402
from policies.tests.test_policies import write_episode  # noqa: E402

ACTIONS = ("continue", "reset_context", "rollback", "restart", "stop")


@pytest.fixture
def episodes(tmp_path):
    return [Episode.load(write_episode(tmp_path / f"run{i}", task=f"t{i}")) for i in range(3)]


def test_labels_follow_the_best_action(episodes):
    cp10, cp20 = pomdp.points(episodes[0])
    # cp10: stop fails; reset 1.0 beats continue 0.5 and restart 0.5 -> R. Rollback at the
    # first point is restart's state and is left out.
    assert pomdp.label(cp10) == "R" and "rollback" not in cp10.success
    # cp20: stop fails; reset and restart both 1.0, reset is the lesser intervention -> R
    assert pomdp.label(cp20) == "R"
    assert cp10.first and not cp10.last and cp20.last and not cp20.first
    assert cp10.segment_cost == pytest.approx(0.010)   # base steps 11-20


def test_label_s_when_stop_passes_and_x_when_nothing_works():
    mk = lambda succ: pomdp.Point("t", True, True, (False, False, 1), succ, {}, 0.0)
    assert pomdp.label(mk({"stop": 1.0, "continue": 0.0})) == "S"
    assert pomdp.label(mk({"stop": 0.0, "continue": 0.0, "restart": 0.0})) == "X"
    assert pomdp.label(mk({"stop": 0.0, "continue": 0.5, "reset_context": 0.5})) == "C"   # tie -> continue
    assert pomdp.label(mk({"stop": 0.0, "continue": 0.3, "restart_full": 0.6})) == "X"


def test_fitted_distributions_are_normalized(episodes):
    m = pomdp.fit(episodes, ACTIONS)
    assert sum(m.prior.values()) == pytest.approx(1)
    for h in pomdp.HIDDEN:
        assert sum(m.O[h].values()) == pytest.approx(1)
        assert sum(m.T[h].values()) == pytest.approx(1)
        assert all(m.T[h][h2] == 0 for h2 in pomdp.HIDDEN if h2[0] != h[0])   # d is static
        assert m.success[h]["stop"] == (1.0 if h[1] == "S" else 0.0)
    b = m.belief([(False, False), (False, True)])
    assert sum(b.values()) == pytest.approx(1)


def test_qmdp_is_at_least_as_optimistic_about_continuing(episodes):
    m = pomdp.fit(episodes, ACTIONS)
    b = m.belief([(False, False)])
    for lam in (0, 10):
        ex = m.q_values(b, True, False, lam, "exact")["continue"]
        qm = m.q_values(b, True, False, lam, "qmdp")["continue"]
        assert qm >= ex - 1e-12


def test_last_point_is_known_without_looking_ahead():
    o = lambda **kw: Observation(**{"label": "cp10", "kind": "fixed", "step": 10, "steps_left": 20, "is_last": False,
                                    "submitted": False, "visible_pass": False, "visible_failed": 0,
                                    "tokens_so_far": 0, **kw})
    assert not pomdp.is_last(o())
    assert pomdp.is_last(o(step=20, steps_left=10))
    assert pomdp.is_last(o(kind="early_submit", submitted=True))
    # is_last itself (lookahead in the evaluator) is not what decides
    assert not pomdp.is_last(o(is_last=True))


def test_policy_plays_episodes_and_resets_between_them(episodes):
    policy = pomdp.BeliefPolicy(pomdp.fit(episodes, ACTIONS), lam=0.0)
    for ep in episodes + episodes:
        r = rollout(policy, ep)
        assert r["action"] in ACTIONS
    with pytest.raises(RuntimeError):   # a later decision point without the earlier ones
        pomdp.BeliefPolicy(policy.model, lam=0.0).act(Observation("cp20", "fixed", 20, 10, True, False, True, 0, 0, history=(False,)))


def test_leave_one_task_out_never_fits_on_the_task_it_plays(episodes, monkeypatch):
    seen = []
    real_fit = pomdp.fit

    def spy(eps, *a, **kw):
        seen.append({e.task_id for e in eps})
        return real_fit(eps, *a, **kw)

    monkeypatch.setattr(pomdp, "fit", spy)
    res = pomdp.loto(episodes, ACTIONS, 0.0, "exact")
    assert res["tasks"] == 3
    assert sorted(map(sorted, seen)) == [["t0", "t1"], ["t0", "t2"], ["t1", "t2"]]


def test_oracle_is_an_upper_bound(episodes):
    from policies.baselines import baselines
    from policies.evaluate import evaluate
    for lam in (0.0, 10.0):
        best = max(r["summary"]["reward"][str(lam)] for r in evaluate(baselines(), episodes, [lam]).values())
        assert pomdp.oracle(episodes, lam, ACTIONS, [lam])["summary"]["reward"][str(lam)] >= best - 1e-12


def test_observation_features():
    assert pomdp.feature("visible3", False, True, 5) == "pass"
    assert pomdp.feature("visible3", False, False, 0) == "none"   # nothing passed: the tests did not run
    assert pomdp.feature("visible3", False, False, 7) == "fail"
    assert len(pomdp.obs_space(("submitted", "visible3"))) == 6
    assert pomdp.obs_space(()) == ((),)


@pytest.mark.skipif(not glob.glob(str(REPO / "runs/stage2-issues/stage2-issues-*")), reason="no stage 2 data")
def test_runs_on_the_real_stage2_data():
    runs = [Path(p) for p in sorted(glob.glob(str(REPO / "runs/stage2-issues/stage2-issues-*")))]
    eps, actions = pomdp.load_episodes(runs, REPO / "runs/stage2-restart-full")
    assert "restart_full" in actions and len(eps) == 24
    res = pomdp.loto(eps, actions, 10.0, "exact", [10.0])
    assert res["tasks"] == 24 and 0 <= res["summary"]["success_fixed"] <= 1
