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
from harness.ledger import BudgetExceeded, Ledger, Usage, usage_from_response  # noqa: E402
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


def test_ledger_refuses_unpriced_and_over_cap(tmp_path):
    with pytest.raises(BudgetExceeded):
        Ledger(tmp_path / "l", model="anthropic/x", prices={}, max_calls=10, max_cost_usd=1, max_output_tokens=10)
    led = Ledger(tmp_path / "l", model="m", prices={"m": REALISH}, max_calls=2, max_cost_usd=0.05,
                 max_output_tokens=1000)
    msgs = [{"role": "user", "content": "x" * 1000}]
    led.check(msgs)                                  # worst case ~ $0.008: allowed
    led.record(usage=Usage(10_000, 0, 0, 100), run_id="r", task_id="t", branch="b", step=1, latency_s=0)
    with pytest.raises(BudgetExceeded, match="cost cap"):
        led.check([{"role": "user", "content": "x" * 100_000}])   # worst case would cross $0.05
    led.record(usage=Usage(1, 0, 0, 1), run_id="r", task_id="t", branch="b", step=2, latency_s=0)
    with pytest.raises(BudgetExceeded, match="call cap"):
        led.check(msgs)
    reloaded = Ledger(tmp_path / "l", model="m", prices={"m": REALISH}, max_calls=2, max_cost_usd=0.05,
                      max_output_tokens=1000)
    assert reloaded.calls == 2 and reloaded.cost == pytest.approx(led.cost)


def test_budget_stops_before_spending(tmp_path, store, templates):
    led = Ledger(tmp_path / "l", model="fake/scripted", prices={"fake/scripted": REALISH},
                 max_calls=2, max_cost_usd=10, max_output_tokens=10)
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
    assert summary["ledger"]["calls"] == hrun.plan(cfg)["per_task_max_calls"] == 4 + 7 * 2

    rows = [json.loads(l) for l in (out / "outcomes.jsonl").read_text().splitlines()]
    assert len(rows) == 2 * 5
    st = CheckpointStore(out / "store.git", manifest.snapshot_dir("flask"), FLASK_BASE)

    def marker(row):
        return subprocess.run(["git", "show", f"{row['end_commit']}:marker.txt"], cwd=st.path,
                              capture_output=True, text=True).stdout.split()

    by = {(r["decision_point"], r["action"]): r for r in rows}
    assert by[("cp2", "rollback")]["reused_from"] == "restart"
    assert marker(by[("cp4", "stop")]) == ["base1", "base2", "base3", "base4"]
    assert marker(by[("cp4", "continue")]) == ["base1", "base2", "base3", "base4", "cp4-continue-r0"]
    assert marker(by[("cp4", "reset_context")])[-1] == "cp4-reset_context-r0"
    assert marker(by[("cp4", "rollback")]) == ["base1", "base2", "cp4-rollback-r0"]
    assert marker(by[("cp4", "restart")]) == ["cp4-restart-r0"]
    assert all(r["heldout"]["checker"]["collected"] for r in rows if "heldout" in r)

    for f in out.rglob("*"):   # the key is never written anywhere in the run's output
        if f.is_file() and "store.git" not in f.parts:
            assert SENTINEL not in f.read_text(errors="ignore"), f
