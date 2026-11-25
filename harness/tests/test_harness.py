"""Harness tests. They use the scripted fake model only: no network, no API spend.

Run:  ~/.cache/cs238/venvs/harness/bin/python -m pytest harness/tests -q
Needs benchmark/fetch.py and benchmark/setup_env.py to have been run, and bwrap.
Most tests use the Flask snapshot because its tests are fast.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "benchmark"))
import harness  # noqa: E402,F401  (sets mini-SWE-agent env vars before it is imported)
import manifest  # noqa: E402
from minisweagent.exceptions import FormatError  # noqa: E402

from harness import actions, config as hconfig, grade  # noqa: E402
from harness import run as hrun  # noqa: E402
from harness.agent import BranchAgent  # noqa: E402
from harness.ledger import BudgetExceeded, Ledger, SpendLog, Usage, price, usage_from_response  # noqa: E402
from harness.models import ScriptedModel, WorkerModel  # noqa: E402
from harness.sandbox import WORKSPACE, SandboxEnvironment  # noqa: E402
from harness.store import CheckpointStore  # noqa: E402

DATA = manifest.load()
FLASK_BASE = DATA["repos"]["flask"]["base_commit"]
FLASK_VENV = manifest.venv_dir("flask")
SENTINEL = "sk-ant-SENTINEL-must-never-appear"
REALISH = {"input": 1.0, "cache_write": 1.25, "cache_read": 0.1, "output": 5.0}  # test rates only

pytestmark = pytest.mark.skipif(not (manifest.snapshot_dir("flask") / ".git").exists() or not FLASK_VENV.exists(),
                                reason="run benchmark/fetch.py and benchmark/setup_env.py first")


@pytest.fixture
def cfg():
    c = hconfig.load()
    c["worker"]["model"] = "fake/scripted"
    c["schedule"]["extra_arms"] = []   # tests of the restart_full arm opt in
    return c


@pytest.fixture
def templates(cfg):
    return hconfig.templates(cfg)


@pytest.fixture
def store(tmp_path):
    return CheckpointStore(tmp_path / "store.git", manifest.snapshot_dir("flask"), FLASK_BASE)


def sh(env, cmd):
    return env.execute({"command": cmd})


def free_ledger(tmp_path, name="ledger.jsonl"):
    return Ledger(tmp_path / name, model="fake/scripted", prices={"fake/scripted": {k: 0.0 for k in REALISH}},
                  max_calls=0, max_cost_usd=0.0, max_output_tokens=100)


# --- sandbox --------------------------------------------------------------

def test_sandbox_isolation(tmp_path, store, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:1")
    ws = store.new_workspace(tmp_path / "ws")
    env = SandboxEnvironment(workspace=ws, venv=FLASK_VENV, timeout=5)

    out = sh(env, "env")["output"]
    assert SENTINEL not in out and "HTTPS_PROXY" not in out and "PYTHONPATH=/workspace/src" in out
    net = sh(env, "python -c \"import socket; socket.create_connection(('1.1.1.1', 443), timeout=3)\"")
    assert net["returncode"] != 0 and "unreachable" in net["output"].lower()
    # Nothing outside the binds: not the store, not RefactorBench (checkers), not $HOME.
    for hidden in (store.path, manifest.refactorbench_dir(), Path.home() / ".ssh", tmp_path):
        assert sh(env, f"test -e {hidden}")["returncode"] != 0, hidden
    # A real shell: rm works (the probe's CLI permission layer blocked this).
    assert sh(env, "rm src/flask/debughelpers.py && test ! -e src/flask/debughelpers.py")["returncode"] == 0
    assert not (ws / "src/flask/debughelpers.py").exists()
    assert sh(env, "python -c 'import flask, sys; print(flask.__file__)'")["output"].startswith(f"{WORKSPACE}/src/flask")
    slow = sh(env, "sleep 30")
    assert slow["returncode"] == -1 and "timed out" in slow["exception_info"]


# --- checkpoint store -----------------------------------------------------

def tree_of(root: Path) -> dict[str, str]:
    files = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if rel.parts[0] == ".git":
            continue
        if p.is_symlink():
            files[str(rel)] = "->" + os.readlink(p)
        elif p.is_file():
            files[str(rel)] = p.read_bytes().hex()
    return files


def test_snapshot_restore_roundtrip(tmp_path, store):
    ws = store.new_workspace(tmp_path / "ws")
    (ws / "src/flask/templating.py").write_text("# changed\n")
    (ws / "src/flask/debughelpers.py").unlink()
    (ws / "new_module.py").write_text("x = 1\n")
    (ws / "t.py").write_text("scratch\n")                    # a name flask's .gitignore doesn't cover
    (ws / "src/__pycache__").mkdir()
    (ws / "src/__pycache__/junk.pyc").write_bytes(b"\0")    # ignored by .gitignore: still captured
    (ws / "link").symlink_to("new_module.py")
    commit = store.snapshot(ws, None, "test")
    restored = store.restore(commit, tmp_path / "restored")
    assert tree_of(restored) == tree_of(ws)
    assert store.inner_git_state(restored) == {"head_is_base": True, "stash_empty": True}
    assert store.changed_files(FLASK_BASE, commit)  # diff against the original is non-empty


def test_branches_are_isolated(tmp_path, store):
    ws = store.new_workspace(tmp_path / "ws")
    (ws / "a.txt").write_text("cp\n")
    cp = store.snapshot(ws, None, "cp")
    b1 = store.restore(cp, tmp_path / "b1")
    b2 = store.restore(cp, tmp_path / "b2")
    (b1 / "a.txt").write_text("b1 edit\n")
    assert (b2 / "a.txt").read_text() == "cp\n"
    assert store.snapshot(b2, cp, "b2") != store.snapshot(b1, cp, "b1")


def test_diff_survives_non_utf8_bytes(tmp_path, store):
    # held-out schemathesis-3933 crashed building a rollback prompt: the diff held a 0xc1 byte
    ws = store.new_workspace(tmp_path / "ws")
    cp = store.snapshot(ws, None, "cp")
    (ws / "latin1.txt").write_bytes(b"caf\xc1 au lait\n")
    later = store.snapshot(ws, cp, "later")
    assert "latin1.txt" in store.diff(cp, later)


def test_inner_git_violation_is_recorded(tmp_path, store):
    ws = store.new_workspace(tmp_path / "ws")
    env = SandboxEnvironment(workspace=ws, venv=FLASK_VENV)
    sh(env, "echo x >> README.md && git -c user.email=a@b -c user.name=a commit -qam oops")
    assert store.inner_git_state(ws)["head_is_base"] is False


# --- agent and ledger -----------------------------------------------------

def make_agent(tmp_path, store, templates, script, ledger=None, branch="b"):
    ws = store.new_workspace(tmp_path / f"ws-{branch}")
    env = SandboxEnvironment(workspace=ws, venv=FLASK_VENV)
    ledger = ledger or free_ledger(tmp_path, f"{branch}.jsonl")
    return BranchAgent(ScriptedModel(script, templates), env, ledger, templates,
                       run_id="t", task_id="t", branch=branch), ledger


def test_step_cap_is_exact(tmp_path, store, templates):
    agent, ledger = make_agent(tmp_path, store, templates, [f"echo {i}" for i in range(10)])
    res = agent.run_steps(agent.initial_messages("task"), 3, first_step=0)
    assert res == {"exit_status": "StepsExhausted", "steps_taken": 3}
    assert ledger.calls == 3 and [e["step"] for e in ledger.entries] == [1, 2, 3]
    assert sum(m["role"] == "assistant" for m in agent.messages) == 3


def test_submit_ends_branch_early(tmp_path, store, templates):
    agent, ledger = make_agent(tmp_path, store, templates, ["echo hi", "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"])
    res = agent.run_steps(agent.initial_messages("task"), 10, first_step=0)
    assert res == {"exit_status": "Submitted", "steps_taken": 2} and ledger.calls == 2


def test_format_error_costs_a_step(tmp_path, store, templates):
    class Garbled(ScriptedModel):
        def query(self, messages, **kw):
            msg = super().query(messages)
            raise FormatError({"role": "user", "content": "no tool call",
                               "extra": {"interrupt_type": "FormatError", "response": msg["extra"]["response"]}})
    ws = store.new_workspace(tmp_path / "ws")
    ledger = free_ledger(tmp_path)
    agent = BranchAgent(Garbled(["echo"] * 5, templates), SandboxEnvironment(workspace=ws, venv=FLASK_VENV),
                        ledger, templates, run_id="t", task_id="t", branch="b")
    res = agent.run_steps(agent.initial_messages("task"), 5, first_step=0)
    assert res["exit_status"] == "RepeatedFormatError" and res["steps_taken"] == 3 and ledger.calls == 3


def test_usage_split():
    u = usage_from_response({"usage": {"prompt_tokens": 1000, "completion_tokens": 50,
                                       "cache_read_input_tokens": 900, "cache_creation_input_tokens": 60}})
    assert u == Usage(input=40, cache_write=60, cache_read=900, output=50)
    with pytest.raises(ValueError):
        usage_from_response({"usage": {"prompt_tokens": 10, "cache_read_input_tokens": 20}})


def roomy_spend(tmp_path):
    return SpendLog(tmp_path / "spend.jsonl", max_total_calls=1000, max_total_cost_usd=1000)


def test_ledger_refuses_unpriced_and_over_cap(tmp_path):
    with pytest.raises(BudgetExceeded, match="no price"):
        Ledger(tmp_path / "l", model="anthropic/x", prices={}, max_calls=10, max_cost_usd=1, max_output_tokens=10)
    with pytest.raises(BudgetExceeded, match="SpendLog"):
        Ledger(tmp_path / "l", model="m", prices={"m": REALISH}, max_calls=10, max_cost_usd=1, max_output_tokens=10)
    spend = roomy_spend(tmp_path)
    led = Ledger(tmp_path / "l", model="m", prices={"m": REALISH}, max_calls=2, max_cost_usd=0.05,
                 max_output_tokens=1000, spend=spend)
    msgs = [{"role": "user", "content": "x" * 1000}]
    led.check(msgs)                                  # worst case ~ $0.008: allowed
    led.record(usage=Usage(10_000, 0, 0, 100), run_id="r", task_id="t", branch="b", step=1, latency_s=0)
    with pytest.raises(BudgetExceeded, match="cost cap"):
        led.check([{"role": "user", "content": "x" * 100_000}])   # worst case would cross $0.05
    led.record(usage=Usage(1, 0, 0, 1), run_id="r", task_id="t", branch="b", step=2, latency_s=0)
    with pytest.raises(BudgetExceeded, match="call cap"):
        led.check(msgs)
    reloaded = Ledger(tmp_path / "l", model="m", prices={"m": REALISH}, max_calls=2, max_cost_usd=0.05,
                      max_output_tokens=1000, spend=spend)
    assert reloaded.calls == 2 and reloaded.cost == pytest.approx(led.cost)
    assert spend.calls == 2 and spend.cost == pytest.approx(led.cost)


def test_cumulative_cap_spans_invocations(tmp_path):
    """Each run has a fresh per-run ledger, but the shared SpendLog keeps the total."""
    def invocation(n, run):
        # Each call: worst case ~$0.0030 (2000-token floor at $1.25/M + 100 output at $5/M);
        # actual $0.0025 (2000 input + 100 output). Per-run cap $0.01, cumulative $0.012.
        spend = SpendLog(tmp_path / "spend.jsonl", max_total_calls=1000, max_total_cost_usd=0.012)
        led = Ledger(tmp_path / f"{run}.jsonl", model="m", prices={"m": REALISH}, max_calls=1000,
                     max_cost_usd=0.01, max_output_tokens=100, spend=spend)
        try:
            for i in range(n):
                led.check([{"role": "user", "content": "x"}])
                led.record(usage=Usage(2_000, 0, 0, 100), run_id=run, task_id="t", branch="b", step=i, latency_s=0)
        finally:
            spend.close()
        return led
    first = invocation(3, "run1")                    # $0.0075, under both caps
    assert first.cost == pytest.approx(0.0075)
    with pytest.raises(BudgetExceeded, match="cumulative cost cap"):
        invocation(3, "run2")                        # per-run fine; cumulative stops it on its 2nd call
    assert len((tmp_path / "spend.jsonl").read_text().splitlines()) == 4


def test_estimate_learns_dense_content(tmp_path):
    led = Ledger(tmp_path / "l", model="m", prices={"m": REALISH}, max_calls=100, max_cost_usd=100,
                 max_output_tokens=100, spend=roomy_spend(tmp_path))
    msgs = [{"role": "user", "content": "\u00e9" * 10_000}]
    before = led.worst_case_cost(msgs)
    led.check(msgs)
    chars = led.prompt_chars(msgs)
    led.record(usage=Usage(chars + 2000, 0, 0, 10), run_id="r", task_id="t", branch="b", step=1, latency_s=0)
    assert led.tokens_per_char() == pytest.approx(1.1)          # 1 token/char seen -> bound raised
    assert led.worst_case_cost(msgs) > before
    assert led.worst_case_cost(msgs) * 1e6 >= (chars + 2000) * 1.25   # covers what was actually billed


def test_only_one_paid_runner_at_a_time(tmp_path):
    a = roomy_spend(tmp_path)
    with pytest.raises(RuntimeError, match="lock"):
        roomy_spend(tmp_path)
    a.close()
    roomy_spend(tmp_path).close()                    # free again once the first closes


def test_budget_stops_before_spending(tmp_path, store, templates):
    led = Ledger(tmp_path / "l", model="fake/scripted", prices={"fake/scripted": REALISH},
                 max_calls=2, max_cost_usd=10, max_output_tokens=10, spend=roomy_spend(tmp_path))
    agent, _ = make_agent(tmp_path, store, templates, ["echo"] * 5, ledger=led)
    with pytest.raises(BudgetExceeded):
        agent.run_steps(agent.initial_messages("task"), 5, first_step=0)
    assert led.calls == 2


def test_worker_model_never_stores_key(cfg, templates, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL)
    cfg["worker"]["model"] = "anthropic/claude-haiku-5-5"
    m = WorkerModel(cfg, templates)                  # constructing calls nothing
    assert SENTINEL not in json.dumps(m.serialize(), default=str)
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(RuntimeError, match="not set"):
        WorkerModel(cfg, templates)


# --- actions --------------------------------------------------------------

def test_action_starting_states(tmp_path, store, templates):
    agent, _ = make_agent(tmp_path, store, templates, [])
    task = "Rename X to Y."
    start_msgs = agent.initial_messages(task)
    ws = tmp_path / "ws-b"
    (ws / "edited.py").write_text("y = 1\n")
    c1 = store.snapshot(ws, None, "cp1")
    hist1 = start_msgs + [{"role": "assistant", "content": "did stuff"}]
    hist2 = hist1 + [{"role": "assistant", "content": "more"}, {"role": "exit", "content": "", "extra": {}}]
    (ws / "edited2.py").write_text("z = 2\n")
    c2 = store.snapshot(ws, c1, "cp2")
    cps = [actions.Checkpoint("start", 0, FLASK_BASE, start_msgs),
           actions.Checkpoint("cp10", 10, c1, hist1, visible={"output_tail": "1 failed"}),
           actions.Checkpoint("cp20", 20, c2, hist2, submitted=True, visible={"output_tail": "E  AssertionError"})]
    kw = dict(task_prompt=task, agent=agent, templates=templates, store=store, output_chars=1000)

    cont = actions.build("continue", cps, 2, **kw)
    assert cont.commit == c2 and cont.first_step == 20
    assert cont.messages[-1] == {"role": "user", "content": templates.continue_after_submit}
    assert all(m["role"] != "exit" for m in cont.messages)

    reset = actions.build("reset_context", cps, 2, **kw)
    assert reset.commit == c2 and len(reset.messages) == 2
    body = reset.messages[1]["content"]
    assert task in body and "edited2.py" in body and "E  AssertionError" in body and "did stuff" not in body

    rb2 = actions.build("rollback", cps, 2, **kw)
    assert (rb2.commit, rb2.messages, rb2.equivalent_to) == (c1, hist1, None)
    rb1 = actions.build("rollback", cps, 1, **kw)
    restart = actions.build("restart", cps, 1, **kw)
    assert rb1.equivalent_to == "restart"
    assert (rb1.commit, rb1.messages) == (restart.commit, restart.messages) == (FLASK_BASE, start_msgs)


# --- graders and the runner -----------------------------------------------

def test_checker_fails_on_original(store):
    t = next(t for t in DATA["task_objs"] if t.id == "render-template-str")
    r = grade.checker(store, FLASK_BASE, FLASK_VENV, manifest.refactorbench_dir() / t.checker, timeout=120)
    assert r["collected"] and not r["all_passed"] and r["counts"]["failed"] > 0


def test_end_to_end_fake_run(tmp_path, cfg, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL)
    cfg["schedule"].update(checkpoints=[2, 4], branch_steps=2, repeats=1)
    task = next(t for t in DATA["task_objs"] if t.id == "render-template-str")

    def script_for(branch):
        if branch == "base":
            return ["echo base1 >> marker.txt", "echo base2 >> marker.txt",
                    "echo base3 >> marker.txt", "echo base4 >> marker.txt"]
        return [f"echo {branch} >> marker.txt", "true"]

    out = tmp_path / "run"
    summary = hrun.TaskRun(task, cfg, out, run_id="e2e", visible_args=["tests/test_templating.py"],
                           script_for=script_for).run()
    assert summary["status"] == "complete"
    # 4 base steps + 6 two-step branches: at cp2, rollback reuses restart and continue
    # repeat 0 reuses base steps 3-4; cp4 runs all four rollout actions.
    assert summary["ledger"]["calls"] == hrun.plan(cfg)["per_task_max_calls"] == 4 + 6 * 2
    assert "cumulative_spend" not in summary            # fake runs never touch the spend log

    rows = [json.loads(l) for l in (out / "outcomes.jsonl").read_text().splitlines()]
    assert len(rows) == 2 * 5
    st = CheckpointStore(out / "store.git", manifest.snapshot_dir("flask"), FLASK_BASE)

    def marker(row):
        return subprocess.run(["git", "show", f"{row['end_commit']}:marker.txt"], cwd=st.path,
                              capture_output=True, text=True).stdout.split()

    by = {(r["decision_point"], r["action"]): r for r in rows}
    assert all(r["decision_kind"] == "fixed" for r in rows)
    assert by[("cp2", "rollback")]["reused_from"] == "restart repeat 0"
    assert by[("cp2", "continue")]["reused_from"] == "base steps 3-4"
    assert by[("cp2", "continue")]["end_commit"] == by[("cp4", "stop")]["end_commit"]
    assert marker(by[("cp4", "stop")]) == ["base1", "base2", "base3", "base4"]
    assert marker(by[("cp4", "continue")]) == ["base1", "base2", "base3", "base4", "cp4-continue-r0"]
    assert marker(by[("cp4", "reset_context")])[-1] == "cp4-reset_context-r0"
    assert marker(by[("cp4", "rollback")]) == ["base1", "base2", "cp4-rollback-r0"]
    assert marker(by[("cp4", "restart")]) == ["cp4-restart-r0"]
    graded = [r for r in rows if "heldout" in r]
    for r in graded:   # both checkers and the behavioral tests are recorded for every graded state
        h = r["heldout"]
        assert h["checker_original"]["counts"]["failed"] > 0 and h["behavioral"]["counts"]["failed"] > 0
        assert h["all_passed_original"] is False and h["all_passed_fixed"] is False

    for f in out.rglob("*"):   # the key is never written anywhere in the run's output
        if f.is_file() and "store.git" not in f.parts:
            assert SENTINEL not in f.read_text(errors="ignore"), f


def test_early_submit_is_its_own_decision_point(tmp_path, cfg):
    # Decision points at steps 3 and 6; the base edits once and submits at step 2.
    cfg["schedule"].update(checkpoints=[3, 6], branch_steps=2, repeats=1)
    task = next(t for t in DATA["task_objs"] if t.id == "render-template-str")

    def script_for(branch):
        if branch == "base":
            return ["echo base1 >> marker.txt", "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"]
        return [f"echo {branch} >> marker.txt", "true"]

    out = tmp_path / "run"
    summary = hrun.TaskRun(task, cfg, out, run_id="early", visible_args=["tests/test_templating.py"],
                           script_for=script_for).run()
    assert summary["status"] == "complete"
    cps = sorted(p.name for p in (out / "checkpoints").iterdir())
    assert cps == ["early-submit@2.json"]
    rows = [json.loads(l) for l in (out / "outcomes.jsonl").read_text().splitlines()]
    assert {r["decision_kind"] for r in rows} == {"early_submit"}
    by = {r["action"]: r for r in rows}
    assert by["stop"]["submitted_at_checkpoint"] is True
    assert "reused_from" not in by["continue"]          # no next checkpoint: continue really runs
    assert by["rollback"]["reused_from"] == "restart repeat 0"
    traj = json.loads((out / "trajectories" / "early-submit@2-continue-r0.json").read_text())
    # The submission was a tool call, so the nudge answers it as the tool result (Nov 12 fix).
    nudges = [m for m in traj["messages"] if m.get("content") == hconfig.templates(cfg).continue_after_submit]
    assert [m["role"] for m in nudges] == ["tool"]
    # base 2 steps + continue, reset, restart branches of up to 2 steps each
    assert summary["ledger"]["calls"] == 2 + 3 * 2


def test_tiered_prices_charge_the_whole_request_at_its_tier(cfg, tmp_path):
    entry = cfg["prices"]["anthropic/claude-haiku-5-5"]
    small = Usage(input=0, cache_write=10_000, cache_read=90_000, output=1_000)      # prompt 100k: low tier
    big = Usage(input=0, cache_write=10_000, cache_read=90_001, output=1_000)        # prompt 100,001: high tier
    assert price(small, entry) == pytest.approx((10_000 * 0.125 + 90_000 * 0.01 + 1_000 * 0.50) / 1e6)
    assert price(big, entry) == pytest.approx((10_000 * 0.625 + 90_001 * 0.05 + 1_000 * 2.50) / 1e6)
    led = Ledger(tmp_path / "l", model="anthropic/claude-haiku-5-5", prices=cfg["prices"], max_calls=10,
                 max_cost_usd=1.0, max_output_tokens=4096, spend=roomy_spend(tmp_path))
    msgs = [{"role": "user", "content": "x" * 250_000}]
    # worst case uses the top tier: (chars/2.5 + 2000) * $0.625/M + 4096 * $2.50/M
    chars = led.prompt_chars(msgs)                   # includes JSON quoting
    assert led.worst_case_cost(msgs) == pytest.approx(((chars / 2.5 + 2000) * 0.625 + 4096 * 2.50) / 1e6)
    assert not led.is_free


def test_real_runs_stay_blocked_by_zero_caps(cfg, tmp_path):
    # The caps in pilot.toml were 0 until the key arrived (Nov 9); zero caps must still block.
    led_cfg = hconfig.load()
    led_cfg["budget"].update(max_calls=0, max_cost_usd=0.0)
    spend = roomy_spend(tmp_path)
    led = Ledger(tmp_path / "l", model="anthropic/claude-haiku-5-5", prices=led_cfg["prices"],
                 max_calls=led_cfg["budget"]["max_calls"], max_cost_usd=led_cfg["budget"]["max_cost_usd"],
                 max_output_tokens=4096, spend=spend)
    with pytest.raises(BudgetExceeded):
        led.check([{"role": "user", "content": "hi"}])


def test_base_only_grades_checkpoints_without_branches(tmp_path, cfg):
    cfg["schedule"].update(checkpoints=[2, 4], branch_steps=2, repeats=3)
    task = next(t for t in DATA["task_objs"] if t.id == "stream-template-str")
    out = tmp_path / "run"
    summary = hrun.TaskRun(task, cfg, out, run_id="base", visible_args=[["tests/test_templating.py"]],
                           script_for=lambda b: ["echo x >> m.txt"] * 4, base_only=True).run()
    assert summary["ledger"]["calls"] == 4 == hrun.plan(cfg, base_only=True)["per_task_max_calls"]
    rows = [json.loads(l) for l in (out / "outcomes.jsonl").read_text().splitlines()]
    assert [(r["decision_point"], r["action"]) for r in rows] == [("cp2", "stop"), ("cp4", "stop")]
    assert all("all_passed_fixed" in r["heldout"] for r in rows)
    assert sorted(p.name for p in (out / "trajectories").iterdir()) == ["base.json"]


def test_restart_full_runs_the_rest_of_the_step_cap(tmp_path, cfg):
    # step cap 6, decision points 2 and 4, 2-step branches: restart_full gets 4 steps at
    # cp2 and is exactly restart at cp4 (2 steps left), so it reuses restart there.
    cfg["schedule"].update(checkpoints=[2, 4], branch_steps=2, repeats=1, step_cap=6, extra_arms=["restart_full"])
    task = next(t for t in DATA["task_objs"] if t.id == "render-template-str")

    def script_for(branch):
        return [f"echo {branch} >> marker.txt"] * 6     # never submits inside its budget

    out = tmp_path / "run"
    summary = hrun.TaskRun(task, cfg, out, run_id="full", visible_args=["tests/test_templating.py"],
                           script_for=script_for).run()
    assert summary["status"] == "complete"
    # 4 base + 6 two-step branches (as without the arm) + one 4-step restart_full
    assert summary["ledger"]["calls"] == 4 + 6 * 2 + 4
    # worst case: cp2 (4 steps) then a submission at step 3 (3 steps)
    assert hrun.plan(cfg)["extra_arm_max_calls"] == 7
    rows = [json.loads(l) for l in (out / "outcomes.jsonl").read_text().splitlines()]
    by = {(r["decision_point"], r["action"]): r for r in rows}
    full = by[("cp2", "restart_full")]
    assert (full["step_budget"], full["steps_taken"], full["start_commit"]) == (4, 4, FLASK_BASE)
    st = CheckpointStore(out / "store.git", manifest.snapshot_dir("flask"), FLASK_BASE)
    marker = subprocess.run(["git", "show", f"{full['end_commit']}:marker.txt"], cwd=st.path,
                            capture_output=True, text=True).stdout.split()
    assert marker == ["cp2-restart_full-r0"] * 4          # original files, fresh history, 4 steps
    assert by[("cp4", "restart_full")]["reused_from"] == "restart repeat 0"
    assert by[("cp2", "restart")]["step_budget"] == 2     # the main comparison is unchanged


def test_restart_full_added_to_an_old_run_and_merged(tmp_path, cfg):
    from policies.baselines import baselines
    from policies.evaluate import Episode, evaluate, has_action, supplements_for

    cfg["schedule"].update(checkpoints=[2, 4], branch_steps=2, repeats=2, step_cap=6)
    task = next(t for t in DATA["task_objs"] if t.id == "render-template-str")
    kw = dict(visible_args=["tests/test_templating.py"], script_for=lambda b: [f"echo {b} >> marker.txt"] * 6)
    old = tmp_path / "stage2" / "stage2-old"
    hrun.TaskRun(task, cfg, old, run_id="stage2-old", **kw).run()       # made before the arm existed
    assert not has_action(Episode.load(old), "restart_full")

    cfg["schedule"]["extra_arms"] = ["restart_full"]
    sup = tmp_path / "extra" / "extra-old"
    summary = hrun.TaskRun(task, cfg, sup, run_id="extra-old", checkpoints_from=old, **kw).run()
    assert summary["status"] == "complete" and summary["ledger"]["calls"] == 2 * 4   # cp2 only, 2 repeats
    rows = [json.loads(l) for l in (sup / "outcomes.jsonl").read_text().splitlines()]
    assert {r["action"] for r in rows} == {"restart_full"}               # no base, stop or rollout rows
    assert {r["decision_point"] for r in rows} == {"cp2", "cp4"}
    assert json.loads((sup / "manifest.json").read_text())["checkpoints_from"] == str(old)

    assert supplements_for(old, tmp_path / "extra") == [sup]
    ep = Episode.load(old, supplements_for(old, tmp_path / "extra"))
    assert has_action(ep, "restart_full")
    assert ep.outcomes[("cp4", "restart_full")] == ep.outcomes[("cp4", "restart")]   # reused
    assert all(o.tokens > 0 for o in ep.outcomes[("cp2", "restart_full")])           # its own ledger
    res = evaluate(baselines(extra_actions=["restart_full"]), [ep])
    assert res["fixed-restart_full"]["choices"] == {"restart_full@cp2": 1}
    with pytest.raises(ValueError, match="does not fit"):                # merging twice is refused
        Episode.load(old, [sup, sup])
