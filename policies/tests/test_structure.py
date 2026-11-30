"""Tests for the action-structure analysis (policies/structure.py). No model calls. AI-generated (Claude).

Run: ~/.cache/cs238/venvs/harness/bin/python -m pytest policies/tests/test_structure.py -q
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from policies import structure as S  # noqa: E402
from policies.evaluate import Episode  # noqa: E402
from policies.tests.test_headroom import HAVE_RUNS  # noqa: E402
from policies.tests.test_policies import write_episode  # noqa: E402

needs_runs = pytest.mark.skipif(not HAVE_RUNS, reason="committed run data not present")


# --- statistics ------------------------------------------------------------------------------

def test_clopper_pearson_upper_bound():
    # zero events: the exact one-sided bound solves (1 - p)^n = alpha
    for n in (3, 30, 264):
        assert S.cp_upper(0, n) == pytest.approx(1 - 0.05 ** (1 / n), abs=1e-9)
    assert S.cp_upper(0, 264) == pytest.approx(0.01128, abs=1e-4)      # about 3 / n
    assert S.cp_upper(5, 5) == 1.0 and S.cp_upper(0, 0) == 1.0
    # the bound puts exactly alpha in the lower tail
    u = S.cp_upper(4, 264)
    assert S.binom_cdf(4, 264, u) == pytest.approx(0.05, abs=1e-6)
    assert 4 / 264 < u < S.cp_upper(5, 264)


def test_sign_test_and_spearman():
    assert S.sign_test(9, 0) == pytest.approx(2 / 512)
    assert S.sign_test(0, 0) == 1.0 and S.sign_test(1, 1) == 1.0
    r = S.spearman([1, 2, 3, 4, 5], [10, 20, 30, 40, 50])
    assert r["rho"] == pytest.approx(1.0) and r["p_one_sided"] == pytest.approx(1 / 120)
    assert S.spearman([1, 2, 3], [3, 2, 1])["rho"] == pytest.approx(-1.0)


def test_cluster_bootstrap_keeps_clusters_together():
    # one cluster has 9 points at 1, the other 1 point at 0: the point-weighted mean is 0.9, and
    # a resample can only give 1.0, 0.9 or 0.0, never a mix of individual points
    items = [("a", 1.0)] * 9 + [("b", 0.0)]
    lo, hi = S.cluster_boot(items, n=500)
    assert lo in (0.0, 0.9, 1.0) and hi in (0.0, 0.9, 1.0) and lo <= 0.9 <= hi
    assert S.ratio_boot([("a", 1.0, 2.0), ("b", 0.0, 2.0)], n=500)[1] <= 0.5 + 1e-12


# --- budgets and points on a hand-built episode -----------------------------------------------------

def test_budgets():
    assert S._budget("continue", 10) == 10 and S._budget("restart", 17) == 10 and S._budget("stop", 10) == 0
    assert S._budget("restart_full", 10) == 20 and S._budget("restart_full", 13) == 17
    assert S._budget("restart_full", 20) == 10      # reuses restart's samples


def test_points_on_a_fake_episode(tmp_path):
    ep = Episode.load(write_episode(tmp_path / "run"))
    pts = S.points_of("fake", ep)
    assert [p.label for p in pts] == ["cp10", "cp20"]
    p10, p20 = pts
    assert "rollback" not in p10.ys and "rollback" in p20.ys          # rollback at the first point is restart
    # continue_to_end = always-continue: base to cp20, then continue's repeats there (1, 0)
    assert p10.ys["continue_to_end"] == p20.ys["continue"] == [1.0, 0.0]
    assert p10.budget["continue_to_end"] == 20 and p20.budget["continue_to_end"] == 10
    assert p10.budget["continue"] == 10 and p10.ys["continue"] == [0.0, 1.0]   # base segment, then a branch
    assert all(p.state == "none" for p in pts)       # nothing passes at either point
    lad = S.paired(pts, "continue", "restart")
    # cp10: continue 0.5 vs restart 0.5; cp20: continue 0.5 vs restart 1.0
    assert lad["n"] == 2 and lad["diff"] == pytest.approx(-0.25) and (lad["a_better"], lad["tie"], lad["b_better"]) == (0, 1, 1)
    m = S.monotone(pts)
    assert m["points"] == 2 and m["flat"] == 0


# --- on the committed run data ------------------------------------------------------------------------

@pytest.fixture(scope="module")
def res():
    return S.run()


@needs_runs
def test_reproduces_progress_reports(res):
    for n, r in res["reproduced"].items():
        assert r["match"], n
        want = json.loads((REPO / "results/progress" / n / "results.json").read_text())["sweep"]["0.0"]
        assert r["always_continue"] == pytest.approx(want["baselines"]["always-continue"]["success_fixed"], abs=1e-12)
        assert r["oracle"] == pytest.approx(want["oracle"]["success_fixed"], abs=1e-12)
    assert f"{res['reproduced']['swepro-hard2']['always_continue']:.3f}" == "0.917"
    assert f"{res['reproduced']['swepro-hard']['always_continue']:.3f}" == "0.597"


@needs_runs
def test_checks_fail_loudly_on_a_mismatch(monkeypatch):
    real = S.dataset

    def wrong(name):
        ds = real(name)
        rep = json.loads(json.dumps(ds["report"]))
        rep["sweep"]["0.0"]["baselines"]["always-continue"]["success_fixed"] += 0.01
        return {**ds, "report": rep}

    monkeypatch.setattr(S, "dataset", wrong)
    with pytest.raises(SystemExit, match="reproduction failed"):
        S.run(("swepro-heldout",))


@needs_runs
def test_equal_horizon_means_the_base_run_reached_step_20():
    data = S.load_all(("swepro-hard2", "nov25-heldout"))
    for n, d in data.items():
        for p in d["points"]:
            assert p.equal_horizon == (p.last_step == 20), (n, p.task, p.label)
            assert p.budget["restart_full"] >= p.budget["continue_to_end"]     # restart_full is never shorter
            assert p.step + p.budget["continue_to_end"] == p.last_step + S.BRANCH_STEPS
    # SWE-rebench held-out: no base run reaches step 20, so no rest-of-run comparison is budget-matched
    assert not any(p.equal_horizon for p in data["nov25-heldout"]["points"])


@needs_runs
def test_harm_counts(res):
    h = res["harm"]["pooled"]
    assert (h["continue"]["unsolved"], h["continue"]["samples"]) == (0, 264)
    assert h["continue"]["upper95"] == pytest.approx(S.cp_upper(0, 264))
    assert (h["reset_context"]["unsolved"], h["restart"]["unsolved"]) == (4, 101)
    for n in res["datasets"]:
        for a in S.HARM_ARMS:
            x = res["harm"][n][a]
            assert 0 <= x["unsolved"] <= x["samples"] and x["points_any_unsolved"] <= x["points"]


@needs_runs
def test_environment_experiment(res):
    E = res["environment"]
    assert E["tasks"] == 24
    assert (E["ac"]["up"], E["ac"]["down"]) == (9, 0) and E["ac"]["sign_p"] == pytest.approx(2 / 512)
    assert E["means"]["ac"]["swepro-hard2"] - E["means"]["ac"]["swepro-hard"] == pytest.approx(E["ac"]["mean"])
    # the headroom module's in-sample/cross-fit oracle means
    hr = json.loads((REPO / "results/headroom/results.json").read_text())["headroom"]
    for n in S.PAIR:
        assert E["means"]["oracle_in_sample"][n] == pytest.approx(hr[n]["means"]["oracle_in_sample"])
        assert E["all_fail"][n]["points_all_fail"] == hr[n]["all_fail"]["decision_points_all_fail"]


@needs_runs
def test_regime_construction(res):
    for n in res["datasets"]:
        r = res["regime"][n]
        assert r["gain_on_unstuck_tasks"] == pytest.approx(0.0)        # forced: no gain where AC = 1
        assert r["rec_gain_cross_fit"] <= r["failure_mass"] + 1e-12
        assert r["rec_gain_cross_fit"] <= r["rec_gain_in_sample"] + 1e-12
        if r["failure_mass"]:
            assert r["rescue_rate"] * r["failure_mass"] == pytest.approx(r["rec_gain_cross_fit"])
        # the gain attributed to actions adds up to the gain
        assert sum(r["gain_by_action"].values()) == pytest.approx(r["rec_gain_cross_fit"])
    pr = res["regime_pooled"]
    assert pr["stuck"] == sum(res["regime"][n]["stuck_tasks"] for n in res["datasets"])
    assert pr["clusters"] < pr["task_datasets"]       # the Pro dev tasks are one cluster across both batches


@needs_runs
def test_figure_data_matches_the_tables(res):
    F, P = res["figure"], res["preservation"][S.FIG_SET]
    for s, cells in F.items():
        for a in S.TEN + ("stop",):
            assert cells[a]["n"] == P[s]["means"][a]["n"]
        eq = P[s]["rest_equal"]
        if eq:
            assert cells["continue_to_end_eq"]["mean"] == pytest.approx(eq["mean_a"])
            assert cells["restart_full_eq"]["mean"] == pytest.approx(eq["mean_b"])
    # the old heatmap's 'none' row: restart_full 0.57 vs the 10-step continue 0.52, n = 7
    none = res["none_check"]
    assert len(none) == 7
    assert round(sum(r["continue_10"] for r in none) / 7, 2) == 0.52
    assert round(sum(r["restart_full"] for r in none) / 7, 2) == 0.57


@needs_runs
def test_report_is_generated_and_marked(res, tmp_path):
    S.write(res, tmp_path)
    text = (tmp_path / "REPORT.md").read_text()
    head = text.split("\n## ", 1)[0]
    assert "AI-generated (Claude)" in head and "No model calls" in head and "python -m policies.structure" in head
    committed = REPO / "results" / "structure" / "REPORT.md"
    if committed.exists():   # the committed report is what the script writes now
        assert committed.read_text() == text
    assert not any(isinstance(v, float) and math.isnan(v) for v in json.loads((tmp_path / "results.json").read_text())["points"].values())
