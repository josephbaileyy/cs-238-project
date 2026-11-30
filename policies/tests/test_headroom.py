"""Tests for the headroom analysis (policies/headroom.py). No model calls.

Run: ~/.cache/cs238/venvs/harness/bin/python -m pytest policies/tests/test_headroom.py -q
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from policies import headroom  # noqa: E402
from policies.evaluate import Episode  # noqa: E402
from policies.pomdp import oracle  # noqa: E402
from policies.tests.test_policies import write_episode  # noqa: E402

ACTIONS = ("continue", "reset_context", "rollback", "restart", "stop")
HAVE_RUNS = all((REPO / "runs" / d).is_dir() for d in ("stage2-issues", "heldout-issues", "swepro-hard",
                                                       "swepro-hard2", "swepro-heldout"))
needs_runs = pytest.mark.skipif(not HAVE_RUNS, reason="committed run data not present")


def P(name, ys, cost=0.0, first=True, last=False, action=None):
    a = action or name
    return headroom.Plan(0 if first else 1, "cp", a, first, last, list(ys), cost)


# --- on hand-built plans -----------------------------------------------------------------

def test_cross_fit_scores_on_the_held_out_repeat():
    # restart = (0, 1, 1) wins in-sample (2/3). Every fold picks it; fold 0 scores its 0.
    cont = P("continue", (0, 0, 0), cost=2, first=False, last=True, action="continue")
    a = P("restart", (0, 1, 1), cost=1)
    stop = P("stop", (0,), cost=0)
    ps = [cont, a, stop]
    assert headroom.in_sample(ps).name == "restart@cp"
    cf = headroom.cross_fit(ps)
    # fold 0: A 1.0 -> scores 0; fold 1: A 0.5 -> 1; fold 2: A 0.5 -> 1
    assert cf["value"] == pytest.approx(2 / 3)
    assert cf["picks"] == ["restart@cp"] * 3
    # a plan that is right only by luck loses its edge
    lucky = P("reset_context", (1, 0, 0), cost=1)
    cf2 = headroom.cross_fit([cont, lucky, stop])
    assert cf2["value"] == pytest.approx(0.0)   # never picked where its 1 is held out
    assert headroom.in_sample([cont, lucky, stop]).value == pytest.approx(1 / 3)


def test_ties_go_to_cheaper_or_to_continue():
    cont = P("continue", (1, 1, 1), cost=5, first=False, last=True, action="continue")
    cheap = P("reset_context", (1, 1, 0), cost=1)
    # fold 2 selects on (1, 1): tie -> cheaper plan, which fails its held-out repeat
    assert headroom.cross_fit([cont, cheap])["value"] == pytest.approx(2 / 3)
    assert headroom.cross_fit([cont, cheap], prefer_continue=True)["value"] == pytest.approx(1.0)


def test_in_sample_matches_pomdp_oracle_on_a_fake_episode(tmp_path):
    ep = Episode.load(write_episode(tmp_path / "run"))
    ps = headroom.plans(ep, ACTIONS)
    assert not any(p.action == "rollback" and p.first for p in ps)    # = restart there
    best = headroom.in_sample(ps)
    assert best.value == pytest.approx(oracle([ep], 0.0, ACTIONS)["summary"]["success_fixed"])
    assert headroom.cross_fit(ps)["value"] <= best.value + 1e-12


def _fail_everything(root: Path) -> Path:
    import json
    rows = [json.loads(l) for l in (root / "outcomes.jsonl").read_text().splitlines() if l]
    for r in rows:
        if "heldout" in r:
            r["heldout"] = {"all_passed_fixed": False, "all_passed_original": False}
    (root / "outcomes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return root


def test_all_fail_share(tmp_path):
    ok = Episode.load(write_episode(tmp_path / "ok", task="t1"))           # reset_context passes at cp10
    dead = Episode.load(_fail_everything(write_episode(tmp_path / "dead", task="t2")))
    a = headroom.all_fail([ok, dead])
    assert (a["decision_points"], a["decision_points_all_fail"]) == (4, 2)
    assert (a["tasks"], a["tasks_all_fail"], a["all_fail_tasks"]) == (2, 1, ["t2"])
    assert a["share_decision_points"] == pytest.approx(0.5) and a["share_tasks"] == pytest.approx(0.5)
    # one passing repeat of one action at one point is enough to break all-fail there
    assert headroom.all_fail([ok])["decision_points_all_fail"] == 0
    # an all-fail task: the in-sample oracle scores 0 on it
    assert oracle([dead], 0.0, ACTIONS)["summary"]["success_fixed"] == 0.0


def test_exact_permutation():
    r = headroom.exact_permutation([1.0, 1.0], [0.0, 0.0])
    assert r["diff"] == 1.0 and r["permutations"] == 6 and r["p"] == pytest.approx(2 / 6)
    assert headroom.exact_permutation([], [0.0])["p"] is None


# --- on the committed run data --------------------------------------------------------------

@pytest.fixture(scope="module")
def res():
    return headroom.run()


def _report_row(name: str, policy: str) -> str:
    """The lambda = 0 Success cell of `policy` in results/progress/<name>/REPORT.md."""
    text = (REPO / "results" / "progress" / name / "REPORT.md").read_text()
    sec = text.split("## lambda = 0\n", 1)[1].split("\n## ", 1)[0]
    m = re.search(rf"^\| {re.escape(policy)} \| [^|]+ \| ([0-9.]+) \|", sec, re.M)
    assert m, (name, policy)
    return m.group(1)


@needs_runs
def test_reproduces_the_existing_reports(res):
    for name, h in res["headroom"].items():
        r = h["reproduced"]
        assert r["match"], name
        assert f"{r['oracle']:.3f}" == _report_row(name, "oracle (upper bound)"), name
        assert f"{r['always_continue']:.3f}" == _report_row(name, "always-continue"), name
    # the numbers quoted in the task brief
    assert f"{res['headroom']['swepro-hard2']['reproduced']['oracle']:.3f}" == "0.931"
    assert f"{res['headroom']['swepro-hard2']['reproduced']['always_continue']:.3f}" == "0.917"
    assert f"{res['headroom']['swepro-hard']['reproduced']['oracle']:.3f}" == "0.681"
    assert f"{res['headroom']['swepro-hard']['reproduced']['always_continue']:.3f}" == "0.597"


@needs_runs
def test_cross_fit_never_exceeds_in_sample(res):
    for name, h in res["headroom"].items():
        pt = h["per_task"]
        for t in pt["always_continue"]:
            assert pt["oracle_cross_fit"][t] <= pt["oracle_in_sample"][t] + 1e-12, (name, t)
            assert pt["oracle_cross_fit_ties_continue"][t] <= pt["oracle_in_sample"][t] + 1e-12, (name, t)
            assert pt["task_rule_cross_fit"][t] <= pt["task_rule_in_sample"][t] + 1e-12, (name, t)
            assert pt["oracle_in_sample"][t] >= pt["always_continue"][t] - 1e-12, (name, t)
        m = h["means"]
        assert m["oracle_cross_fit"] <= m["oracle_in_sample"] + 1e-12
        d = h["decomposition"]
        total = d["task_level"]["value"] + d["decision_point_level"]["value"] + d["selection"]["value"]
        assert total == pytest.approx(m["oracle_in_sample"] - m["always_continue"])


@needs_runs
def test_failure_rules_match_the_swepro_notes(res):
    # results/swepro/NOTES.md: 61 RepeatedFormatError rows; 44 "nothing collected" and 286
    # ordinary failures; 56 timed-out commands of 6,412 (raw tool outputs in trajectory files)
    v = res["validation"]["swepro-hard"]
    assert v["RepeatedFormatError_rows"] == 61
    assert v["nothing_collected_failing"] == 44
    assert v["failing_outcomes"] - v["nothing_collected_failing"] == 286
    assert (v["timeouts_raw"], v["commands_raw"]) == (56, 6412)
    # NOTES: the 32k batch has no RepeatedFormatError and no command timeouts
    v2 = res["validation"]["swepro-hard2"]
    assert v2["RepeatedFormatError_rows"] == 0 and v2["timeouts_raw"] == 0


@needs_runs
def test_failure_gains_add_up(res):
    for name, f in res["failures"].items():
        h = res["headroom"][name]["means"]
        tab = f["table"]
        assert sum(r["headroom_in_sample"] for r in tab.values()) == pytest.approx(h["oracle_in_sample"] - h["always_continue"])
        assert sum(r["headroom_cross_fit"] for r in tab.values()) == pytest.approx(h["oracle_cross_fit"] - h["always_continue"])
        assert sum(r["episodes"] for r in tab.values()) == f["tasks"]


@needs_runs
def test_report_is_generated_and_marked(res, tmp_path):
    headroom.write(res, tmp_path)
    text = (tmp_path / "REPORT.md").read_text()
    assert "AI-generated (Claude)" in text.split("\n## ", 1)[0]
    committed = REPO / "results" / "headroom" / "REPORT.md"
    if committed.exists():   # the committed report is what the script writes now
        assert committed.read_text() == text


@needs_runs
def test_all_fail_on_the_run_data(res):
    for name, h in res["headroom"].items():
        a = h["all_fail"]
        assert a["decision_points"] == h["decision_points"] and a["tasks"] == h["tasks"]
        assert 0 <= a["decision_points_all_fail"] <= a["decision_points"]
        for t in a["all_fail_tasks"]:     # nothing passes anywhere: continue and the oracle both score 0
            assert h["per_task"]["always_continue"][t] == 0 and h["per_task"]["oracle_in_sample"][t] == 0
