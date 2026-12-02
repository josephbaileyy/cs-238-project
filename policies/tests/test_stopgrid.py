"""Tests for policies/stopgrid.py, on synthetic run directories in the harness's file format."""
import json
import random
from pathlib import Path

import pytest

from policies import stopgrid as sg

REPO = Path(__file__).resolve().parents[2]


def _msgs(checks):
    """Message history whose commands are `pytest` runs with the given return codes."""
    out = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
    for i, rc in enumerate(checks):
        out.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": f"c{i}", "function": {"arguments": json.dumps({"command": "python -m pytest tests/"})}}]})
        out.append({"role": "tool", "tool_call_id": f"c{i}", "content": json.dumps({"returncode": rc, "output": "ok"})})
    return out


def make_run(root: Path, task_id: str, solved, visible=None, checks=None, submit_at=None, step_cost=0.001,
             status="complete") -> Path:
    """One base-only STOPGRID run: a checkpoint, a graded stop row and a ledger entry per step."""
    d = root / task_id
    (d / "checkpoints").mkdir(parents=True)
    n = len(solved)
    visible = visible or ["fail"] * n
    checks = checks or [None] * n
    (d / "manifest.json").write_text(json.dumps({"task_id": task_id}))
    (d / "summary.json").write_text(json.dumps({"status": status}))
    rows, ledger, rcs = [], [], []
    for i in range(n):
        step = i + 1
        if checks[i] is not None:
            rcs.append(checks[i])
        vis = ({"all_passed": False, "output_tail": "(no visible tests for this task)"} if visible[i] == "no_tests"
               else {"all_passed": visible[i] == "pass", "output_tail": "..."})
        cp = {"label": f"cp{step}", "step": step, "commit": f"c{step}", "messages": _msgs(rcs),
              "submitted": submit_at == step, "visible": vis, "kind": "fixed"}
        (d / "checkpoints" / f"cp{step}.json").write_text(json.dumps(cp))
        rows.append({"decision_point": f"cp{step}", "action": "stop", "repeat": 0,
                     "heldout": {"all_passed_fixed": bool(solved[i]), "all_passed_original": bool(solved[i])}})
        ledger.append({"branch": "base", "step": step, "cost_usd": step_cost})
    (d / "outcomes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (d / "ledger.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ledger))
    return d


def task(solved, visible=None, checks=None, cost=0.001, name="t"):
    n = len(solved)
    visible = visible or ["fail"] * n
    checks = checks or ["none"] * n
    return sg.Task(name, tuple(sg.Step(i + 1, bool(solved[i]), i == n - 1, visible[i], checks[i], cost * (i + 1))
                               for i in range(n)))


# --- loading --------------------------------------------------------------------------------

def test_load_round_trip(tmp_path):
    make_run(tmp_path, "a", solved=[0, 0, 1, 1], visible=["fail", "no_tests", "pass", "pass"],
             checks=[1, None, 0, None], submit_at=4)
    make_run(tmp_path, "b", solved=[0, 0], status="failed")
    tasks, skipped = sg.load(tmp_path)
    assert skipped == ["b"] and len(tasks) == 1
    t = tasks[0]
    assert [s.solved for s in t.steps] == [False, False, True, True]
    assert [s.visible for s in t.steps] == ["fail", "no_tests", "pass", "pass"]
    assert [s.check for s in t.steps] == ["failed", "failed", "passed", "passed"]   # most recent check so far
    assert [s.submitted for s in t.steps] == [False, False, False, True]
    assert t.steps[2].cost == pytest.approx(0.003)


def test_missing_grade_is_an_error(tmp_path):
    d = make_run(tmp_path, "a", solved=[0, 1])
    (d / "outcomes.jsonl").write_text(json.dumps({"decision_point": "cp1", "action": "stop", "repeat": 0,
                                                  "heldout": {"all_passed_fixed": False}}) + "\n")
    with pytest.raises(ValueError, match="cp2"):
        sg.load_task(d)


def test_last_check_reads_pipe_failures():
    msgs = _msgs([0])
    msgs[-1]["content"] = json.dumps({"returncode": 0, "output": "3 failed, 2 passed"})
    assert sg.last_check(msgs) == "failed"
    assert sg.last_check(_msgs([])) == "none"


# --- policies -------------------------------------------------------------------------------

def test_rule_delay():
    t = task([0, 0, 1, 1, 1, 1], visible=["fail", "pass", "pass", "fail", "pass", "pass"])
    assert sg.rule_stop(t, "visible-pass", 0) == 1
    assert sg.rule_stop(t, "visible-pass", 1) == 2
    assert sg.rule_stop(t, "visible-pass", 2) == 5            # never 3 in a row: plain agent's end
    t2 = task([0, 1, 1], visible=["pass", "pass", "pass"], checks=["none", "passed", "passed"])
    assert sg.rule_stop(t2, "visible-pass-and-check-passed", 0) == 1


def test_oracles():
    t = task([0, 0, 1, 0, 1])
    assert sg.oracle_solved(t) == 2
    assert sg.perfect_verifier(task([0, 0, 0])) == 0
    assert sg.oracle_solved(task([0, 0, 0])) == 2
    assert sg.hindsight(t, 0.0) == 2
    assert sg.hindsight(task([0, 0, 1], cost=1.0), 10.0) == 0   # success not worth its spend at lambda 10


def test_choose_rule_respects_success_loss():
    # visible pass at step 1 everywhere, but only half the tasks are solved then: stopping loses success
    bad = [task([i % 2, 1, 1], visible=["pass"] * 3) for i in range(10)]
    assert sg.choose_rule(bad) not in {n for n, (s, k) in sg.RULES.items() if s == "visible-pass" and k == 0}
    good = [task([0, 1, 1, 1], visible=["fail", "pass", "pass", "pass"]) for _ in range(10)]
    assert sg.choose_rule(good) == "visible-pass (k=0)"


# --- POMDP ----------------------------------------------------------------------------------

def _informative(n_tasks=12, seed=0):
    """Visible tests pass exactly when solved; tasks solve at a random step and run to step 30."""
    rng, out = random.Random(seed), []
    for j in range(n_tasks):
        k = rng.randint(3, 20)
        solved = [i >= k for i in range(30)]
        out.append(task(solved, visible=["pass" if s else "fail" for s in solved], cost=0.002, name=f"t{j}"))
    return out


def test_pomdp_stops_when_done_is_visible():
    tasks = _informative()
    m = sg.fit(tasks[1:])
    assert m.p_break < 0.05 and m.obs[True][("pass", "none")] > 0.9
    i = sg.pomdp_stop(tasks[0], m, 10.0, sg.values(m, 10.0))
    assert i == sg.oracle_solved(tasks[0])


def test_pomdp_never_stops_early_for_free_when_breaks_are_rare():
    tasks = _informative()
    m = sg.fit(tasks[1:])
    # at lambda 0 an early stop can only lose; it stops on a solved state (ties) or runs to the end
    i = sg.pomdp_stop(tasks[0], m, 0.0, sg.values(m, 0.0))
    assert tasks[0].steps[i].solved


# --- whole analysis -------------------------------------------------------------------------

def test_headline_a_when_done_is_visible():
    res = sg.analyze(_informative(24))
    assert res["headline"] == "A"
    assert res["primary_loto_rule"]["capture"] == pytest.approx(1.0)
    assert res["describe"]["n_broken_after_solved"] == 0


def test_headline_b_when_signals_are_noise():
    rng, tasks = random.Random(1), []
    for j in range(24):
        k = rng.randint(3, 20)
        solved = [i >= k for i in range(30)]
        tasks.append(task(solved, visible=[rng.choice(["pass", "fail"]) for _ in range(30)], name=f"t{j}"))
    res = sg.analyze(tasks)
    assert res["headline"] == "B"
    assert 0 < res["verifier_saving_share_of_spend"] < 1


def test_bootstrap_is_deterministic():
    d = [0, 0, -1, 0, 1, 0, 0, -1]
    assert sg.boot_ci(d) == sg.boot_ci(d)
    lo, hi = sg.boot_ci(d)[1:]
    assert lo <= sg.boot_ci(d)[0] <= hi


def test_report_writes(tmp_path):
    for j in range(4):
        make_run(tmp_path / "runs", f"t{j}", solved=[0] * j + [1] * (6 - j), visible=["pass"] * 6, submit_at=6)
    tasks, skipped = sg.load(tmp_path / "runs")
    sg.write(sg.analyze(tasks), tmp_path / "out", skipped, tmp_path / "runs")
    text = (tmp_path / "out" / "REPORT.md").read_text()
    assert "Decision (pre-registered)" in text and "| t3 |" in text
    assert json.loads((tmp_path / "out" / "results.json").read_text())["n_tasks"] == 4


@pytest.mark.skipif(not (REPO / "runs" / "swepro-hard2").is_dir(), reason="run data not checked out")
def test_smoke_on_real_run_files():
    """Real harness output (sparse checkpoints 10/20/submit): the loader and analysis run."""
    tasks, _ = sg.load(REPO / "runs" / "swepro-hard2")
    assert len(tasks) == 24
    assert sg.analyze(tasks)["headline"] in {"A", "B"}


def test_one_task_dry_run(tmp_path):
    """The plan's dry-run check (one task) runs; with nothing to train on, both learned stops are the plain agent's."""
    make_run(tmp_path / "runs", "a", solved=[0, 1] + [1] * 28, visible=["pass"] * 30)
    tasks, _ = sg.load(tmp_path / "runs")
    res = sg.analyze(tasks)
    sg.write(res, tmp_path / "out", [], tmp_path / "runs")
    assert res["primary_loto_rule"]["success_diff"][0] == 0
