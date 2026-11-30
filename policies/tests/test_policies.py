"""Tests for the baselines and the offline evaluator (issue #7). No model calls.

Run: ~/.cache/cs238/venvs/harness/bin/python -m pytest policies/tests -q
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from policies.baselines import (AcceptSubmit, AlwaysContinue, FixedAction, Observation, ResetOnSchedule,  # noqa: E402
                                RestartAfterKFailures, StopOnSubmitAndVisiblePass, StopOnVisiblePass,
                                baselines)
from policies.evaluate import Episode, evaluate, frontier, rollout  # noqa: E402


# --- a hand-built episode with known numbers ----------------------------------------

def heldout(fixed: bool, original: bool | None = None) -> dict:
    return {"all_passed_fixed": fixed, "all_passed_original": fixed if original is None else original}


def write_episode(root: Path, task="t1") -> Path:
    """cp10: visible FAIL; cp20: visible PASS. Every base step costs $0.001 (100 tokens).

    Held-out success by (decision point, action), 2 repeats each:
      cp10 stop 0 | reset 1,1 | restart 0,1 | rollback = restart | continue r0 = base segment (= cp20 state, fails)
      cp20 stop 0 | continue 1,0 | reset 1,1 | rollback 0,0 | restart 1,1
    """
    root.mkdir(parents=True)
    (root / "manifest.json").write_text(json.dumps({"task_id": task, "schedule": {"step_cap": 30}}))
    (root / "checkpoints").mkdir()
    for label, step, vis in [("cp10", 10, False), ("cp20", 20, True)]:
        (root / "checkpoints" / f"{label}.json").write_text(json.dumps(
            {"label": label, "step": step, "kind": "fixed", "submitted": False,
             "visible": {"all_passed": vis, "counts": {"failed": 0 if vis else 3, "error": 0}}}))
    led = [{"branch": "base", "step": s, "input": 100, "cache_write": 0, "cache_read": 0, "output": 0,
            "cost_usd": 0.001} for s in range(1, 21)]
    rows = []

    def row(dp, action, r, ok, vis=False, cost=0.0, **extra):
        rows.append({"decision_point": dp, "action": action, "repeat": r, "visible": {"all_passed": vis},
                     "heldout": heldout(ok), **extra})
        if cost:
            led.extend({"branch": f"{dp}-{action}-r{r}", "step": 0, "input": 1000, "cache_write": 0,
                        "cache_read": 0, "output": 0, "cost_usd": cost / 2} for _ in range(2))

    row("cp10", "stop", 0, False)
    row("cp10", "continue", 0, False, vis=True, reused_from="base steps 11-20")
    row("cp10", "continue", 1, True, cost=0.010)
    row("cp10", "reset_context", 0, True, cost=0.004)
    row("cp10", "reset_context", 1, True, cost=0.006)
    row("cp10", "restart", 0, False, cost=0.002)
    row("cp10", "restart", 1, True, cost=0.004)
    rows.append({"decision_point": "cp10", "action": "rollback", "repeat": 0, "reused_from": "restart repeat 0"})
    rows.append({"decision_point": "cp10", "action": "rollback", "repeat": 1, "reused_from": "restart repeat 1"})
    row("cp20", "stop", 0, False, vis=True)
    row("cp20", "continue", 0, True, vis=True, cost=0.010)
    row("cp20", "continue", 1, False, vis=True, cost=0.010)
    row("cp20", "reset_context", 0, True, vis=True, cost=0.005)
    row("cp20", "reset_context", 1, True, vis=True, cost=0.005)
    row("cp20", "rollback", 0, False, cost=0.008)
    row("cp20", "rollback", 1, False, cost=0.008)
    row("cp20", "restart", 0, True, vis=True, cost=0.003)
    row("cp20", "restart", 1, True, vis=True, cost=0.003)
    (root / "outcomes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (root / "ledger.jsonl").write_text("".join(json.dumps(e) + "\n" for e in led))
    return root


@pytest.fixture
def episode(tmp_path):
    return Episode.load(write_episode(tmp_path / "run"))


@pytest.mark.parametrize("policy, where, success, cost", [
    (AlwaysContinue(), "continue@cp20", 0.5, 0.020 + 0.010),
    (StopOnVisiblePass(), "stop@cp20", 0.0, 0.020),          # naive: cp10 fails visible, cp20 passes
    (StopOnSubmitAndVisiblePass(), "continue@cp20", 0.5, 0.030),   # never submitted: runs to the cap
    (RestartAfterKFailures(1), "restart@cp10", 0.5, 0.010 + 0.003),
    (RestartAfterKFailures(2), "continue@cp20", 0.5, 0.030),  # only one failing checkpoint in a row
    (FixedAction("stop"), "stop@cp10", 0.0, 0.010),
    (FixedAction("reset_context"), "reset_context@cp10", 1.0, 0.010 + 0.005),
    (FixedAction("rollback"), "rollback@cp10", 0.5, 0.010 + 0.003),   # reused restart at cp10
    (ResetOnSchedule(), "reset_context@cp20", 1.0, 0.020 + 0.005),
    (AcceptSubmit(), "continue@cp20", 0.5, 0.030),           # never submitted: same as always-continue
])
def test_rollout_choices_and_expected_values(episode, policy, where, success, cost):
    r = rollout(policy, episode)
    assert f"{r['action']}@{r['decision_point']}" == where
    assert r["success_fixed"] == pytest.approx(success)
    assert r["cost_usd"] == pytest.approx(cost)


def test_false_acceptance_counts_visible_pass_heldout_fail(episode):
    assert rollout(StopOnVisiblePass(), episode)["false_acceptance"] == 1.0   # stop@cp20: visible pass, held-out fail
    assert rollout(AlwaysContinue(), episode)["false_acceptance"] == 0.5      # one of two repeats


def test_tokens_include_base_prefix(episode):
    # base prefix to cp10: 10 steps x 100 tokens; restart branches: 2 calls x 1000 tokens each repeat
    assert rollout(RestartAfterKFailures(1), episode)["tokens"] == 1000 + 2000


def test_policies_never_see_heldout(episode):
    seen = []

    class Spy(AlwaysContinue):
        name = "spy"

        def act(self, obs):
            seen.append(obs)
            return "continue"

    rollout(Spy(), episode)
    assert [o.label for o in seen] == ["cp10", "cp20"] and seen[1].history == (False,)
    fields = set(Observation.__dataclass_fields__)
    assert not any("held" in f or "success" in f or "checker" in f for f in fields)


def test_evaluate_averages_per_task_then_over_tasks(tmp_path):
    eps = [Episode.load(write_episode(tmp_path / f"r{i}", task=t)) for i, t in enumerate(["a", "a", "b"])]
    res = evaluate(baselines(), eps, lambdas=(0.0, 100.0))
    s = res["fixed-reset_context"]["summary"]
    assert s["success_fixed"] == 1.0 and res["fixed-reset_context"]["tasks"] == 2 and res["fixed-reset_context"]["episodes"] == 3
    assert s["reward"]["100.0"] == pytest.approx(1.0 - 100 * 0.015)
    best = frontier(res, (0.0, 100.0))
    assert best["0.0"] in ("fixed-reset_context", "reset-at-last")
    assert best["100.0"] == "fixed-reset_context"   # same success as reset-at-last, cheaper


# --- the evaluator reads real runner output (fake model, no API) -----------------------

def test_evaluates_a_real_fake_model_run(tmp_path):
    if shutil.which("bwrap") is None:
        pytest.skip("needs bubblewrap")
    sys.path.insert(0, str(REPO / "benchmark"))
    import manifest  # noqa: E402
    if not (manifest.snapshot_dir("flask") / ".git").exists():
        pytest.skip("run benchmark/fetch.py and setup_env.py first")
    import harness  # noqa: F401,E402
    from harness import config as hconfig, run as hrun  # noqa: E402

    cfg = hconfig.load()
    cfg["worker"]["model"] = "fake/scripted"
    cfg["schedule"].update(checkpoints=[2, 4], branch_steps=2, repeats=1)
    task = next(t for t in manifest.load()["task_objs"] if t.id == "stream-template-str")
    out = tmp_path / "run"
    hrun.TaskRun(task, cfg, out, run_id="eval", visible_args=[["tests/test_templating.py"]],
                 script_for=lambda b: ["echo x >> marker.txt", "true", "true", "true"]).run()
    ep = Episode.load(out)
    assert [c["label"] for c in ep.checkpoints] == ["cp2", "cp4"]
    res = evaluate(baselines(), [ep])
    assert set(res) == {p.name for p in baselines()}
    for r in res.values():
        assert r["summary"]["success_fixed"] == 0.0          # the script never does the task
    assert res["fixed-stop"]["choices"] == {"stop@cp2": 1}
    naive = res["reference:stop-on-visible-pass-naive"]
    assert naive["choices"] == {"stop@cp2": 1}                     # untouched code passes visible tests
    assert naive["summary"]["false_acceptance"] == 1.0
    assert res["stop-on-submit-and-visible-pass"]["choices"] == {"continue@cp4": 1}   # agent never submitted


def obs(visible_pass: bool, history=(), is_last=False, step=10) -> Observation:
    return Observation(label=f"cp{step}", kind="fixed", step=step, steps_left=30 - step, is_last=is_last,
                       submitted=False, visible_pass=visible_pass, visible_failed=0 if visible_pass else 1,
                       tokens_so_far=0, history=tuple(history))


def test_restart_after_k_counts_consecutive_failures():
    k2 = RestartAfterKFailures(2)
    assert k2.act(obs(False)) == "continue"                         # one failure so far
    assert k2.act(obs(False, history=(False,), step=20)) == "restart"   # two in a row
    assert k2.act(obs(False, history=(False, True), step=20)) == "continue"  # the run was broken
    assert RestartAfterKFailures(1).act(obs(False)) == "restart"
    assert RestartAfterKFailures(1).act(obs(True, history=(False,))) == "continue"


def test_reset_on_schedule_by_step():
    p = ResetOnSchedule(at_step=20)
    assert p.act(obs(False, step=10)) == "continue" and p.act(obs(False, step=20)) == "reset_context"


def test_primary_stop_requires_submission():
    p = StopOnSubmitAndVisiblePass()
    sub = Observation(label="early-submit@7", kind="early_submit", step=7, steps_left=23, is_last=True,
                      submitted=True, visible_pass=True, visible_failed=0, tokens_so_far=0)
    assert p.act(sub) == "stop"
    assert p.act(obs(True)) == "continue"                       # visible pass but not submitted
    assert p.act(Observation(**{**sub.__dict__, "visible_pass": False, "visible_failed": 2})) == "continue"


def test_accept_submit_is_the_plain_agent():
    p = AcceptSubmit()
    sub = Observation(label="early-submit@7", kind="early_submit", step=7, steps_left=23, is_last=True,
                      submitted=True, visible_pass=False, visible_failed=2, tokens_so_far=0)
    assert p.act(sub) == "stop"                                    # accepts its own submit, visible tests or not
    assert p.act(Observation(**{**sub.__dict__, "label": "cp20", "kind": "fixed", "step": 20})) == "stop"   # submit on step 20
    exit_ = Observation(**{**sub.__dict__, "label": "early-exit@12", "kind": "early_exit", "submitted": False})
    assert p.act(exit_) == "stop"                                  # the plain run ends on the error too
    assert p.act(obs(False)) == "continue" and p.act(obs(True, step=20, is_last=True)) == "continue"
    # last in the baseline set, so ties for the best baseline still go to the earlier ones
    assert baselines()[-1].name == "accept-submit"
    assert len({b.name for b in baselines()}) == len(baselines())


def test_accept_submit_stops_at_a_submit_where_always_continue_continues(tmp_path):
    root = write_episode(tmp_path / "run")
    cp = json.loads((root / "checkpoints" / "cp20.json").read_text())
    (root / "checkpoints" / "cp20.json").write_text(json.dumps({**cp, "submitted": True}))
    ep = Episode.load(root)
    r = rollout(AcceptSubmit(), ep)
    assert (r["action"], r["decision_point"]) == ("stop", "cp20")
    assert r["success_fixed"] == 0.0 and r["cost_usd"] == pytest.approx(0.020)   # graded as submitted, no branch
    assert rollout(AlwaysContinue(), ep)["action"] == "continue"
