"""Docker backend tests (harness/docker_env.py, harness/swepro.py). Fake model only.

Run:  ~/.cache/cs238/venvs/harness/bin/python -m pytest harness/tests/test_docker.py -q
Needs Docker and the native image of the test task (benchmark/swepro/native/HARD30_BUILD.md).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid

import pytest

import harness  # noqa: F401  (sets mini-SWE-agent env vars before it is imported)
from minisweagent.exceptions import Submitted

from harness import config as hconfig
from harness.docker_env import BASE_STATE, DockerEnvironment, DockerStore, docker, remove_run_containers
from harness import swepro

TASK = "openlibrary-53d376b1"     # Python, ~5 s test run
SENTINEL = "sk-ant-SENTINEL-must-never-appear"


def _image_ok() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        t = swepro.find_task(TASK)
    except SystemExit:
        return False
    return subprocess.run(["docker", "image", "inspect", t.image], capture_output=True).returncode == 0


pytestmark = pytest.mark.skipif(not _image_ok(), reason="needs Docker and the task's native image")


@pytest.fixture
def run_id():
    rid = f"test-{uuid.uuid4().hex[:8]}"
    yield rid
    remove_run_containers(rid)


@pytest.fixture
def store(tmp_path, run_id):
    return DockerStore(tmp_path / "states", swepro.find_task(TASK).image, run_id=run_id, max_file_bytes=1000)


def sh(env, cmd):
    return env.execute({"command": cmd})


def test_snapshot_restore_roundtrip(store):
    c = store.new_workspace("a")
    env = DockerEnvironment(c)
    victim = sh(env, "git ls-files | grep -v '^\\.' | head -1")["output"].strip()
    unstaged = sh(env, "git ls-files | grep -v '^\\.' | sed -n 2p")["output"].strip()
    sh(env, f"echo new > scratch_t.py; echo more >> README.md; rm {victim}; git rm -q --cached {unstaged}; "
            "ln -s README.md link; mkdir -p d/e && printf z > d/e/f && chmod 755 d/e/f; "
            "head -c 5000 /dev/zero > big.bin; mkdir -p node_modules/x && echo 1 > node_modules/x/y")
    state = store.snapshot(c, None, "t", ref="refs/test/a")
    meta = store.meta(state)
    assert set(meta["files"]) == {"scratch_t.py", "README.md", "link", "d/e/f"}
    assert meta["deleted"] == [victim]                       # unstaged-but-present is not "deleted"
    assert meta["skipped"] == [{"path": "big.bin", "bytes": 5000}]
    assert "+more" in store.diff(BASE_STATE, state)
    c2 = store.restore(state, "b")
    e2 = DockerEnvironment(c2)
    assert sh(e2, "cat scratch_t.py; readlink link; stat -c %a d/e/f; tail -1 README.md")["output"].split() == \
        ["new", "README.md", "755", "more"]
    assert sh(e2, f"test -e {victim} || echo gone; test -e {unstaged} && echo kept")["output"].split() == ["gone", "kept"]
    assert sh(e2, "test -e big.bin || echo no-big; test -e node_modules/x/y || echo no-nm")["output"].split() == \
        ["no-big", "no-nm"]                                  # skipped and pruned paths are not kept
    # Snapshotting a restored container gives back the same files and deletions.
    again = store.meta(store.snapshot(c2, state, "again"))
    assert again["files"] == meta["files"] and again["deleted"] == meta["deleted"]


def test_untouched_container_is_the_base_state(store):
    c = store.new_workspace("a")
    sh(DockerEnvironment(c), "git status --short; ls >/dev/null")
    assert store.snapshot(c, None, "noop") == BASE_STATE


def test_isolation(store, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL)
    monkeypatch.setenv("CS238_ANTHROPIC_API_KEY", SENTINEL)
    env = DockerEnvironment(store.new_workspace("a"), timeout=3)
    out = sh(env, "env; cat /proc/1/environ 2>/dev/null | tr '\\0' '\\n'")["output"]
    assert SENTINEL not in out and "ANTHROPIC" not in out
    net = sh(env, "python3 -c \"import socket; socket.create_connection(('1.1.1.1', 443), 2)\" && echo NET-OK")
    assert "NET-OK" not in net["output"]
    assert sh(env, "pwd")["output"].strip() == "/app"
    t = sh(env, "sleep 20; echo late")
    assert t["returncode"] == -1 and "timed out" in t["exception_info"] and "late" not in t["output"]


def test_submit_and_inner_git(store):
    c = store.new_workspace("a")
    env = DockerEnvironment(c)
    with pytest.raises(Submitted):
        sh(env, "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT; echo done")
    assert store.inner_git_state(c) == {"head_is_base": True, "stash_empty": True}
    sh(env, "git -c user.email=a@b -c user.name=a commit -q --allow-empty -m x")
    assert store.inner_git_state(c)["head_is_base"] is False


def test_end_to_end_fake_gold_run(tmp_path, run_id):
    cfg = hconfig.load()
    cfg["worker"]["model"] = "fake/scripted"
    cfg["schedule"].update(checkpoints=[2, 4], branch_steps=2, step_cap=6, extra_arms=["restart_full"])
    task = swepro.find_task(TASK)
    summary = swepro.DockerTaskRun(task, cfg, tmp_path / "run", run_id=run_id, repeats=1,
                                   script_for=swepro._gold_script(task)).run()
    assert summary["status"] == "complete" and "cumulative_spend" not in summary
    rows = [json.loads(line) for line in (tmp_path / "run" / "outcomes.jsonl").read_text().splitlines()]
    got = {(r["decision_point"], r["action"]): r for r in rows}
    solved = {k: r["heldout"]["all_passed"] for k, r in got.items() if "heldout" in r}
    # The fix lands at step 2: everything that keeps the step-2+ files is solved, restarts are not.
    assert solved == {("cp2", "stop"): True, ("cp2", "continue"): True, ("cp2", "reset_context"): True,
                      ("cp2", "restart"): False, ("cp2", "restart_full"): False,
                      ("cp4", "stop"): True, ("cp4", "continue"): True, ("cp4", "reset_context"): True,
                      ("cp4", "rollback"): True, ("cp4", "restart"): False}
    assert got[("cp2", "rollback")]["reused_from"] == "restart repeat 0"
    assert got[("cp4", "restart_full")]["reused_from"] == "restart repeat 0"
    # reset_context got the diff in its first user message
    reset = json.loads((tmp_path / "run" / "trajectories" / "cp2-reset_context-r0.json").read_text())
    first_user = next(m for m in reset["messages"] if m["role"] == "user")["content"]
    assert "<current_diff>\ndiff --git" in first_user and "/app" in first_user
    # nothing of ours is left running, and no key-like string reached the outputs
    left = docker("ps", "-aq", "--filter", f"label=cs238.run={run_id}").stdout.split()
    assert left == []
    for root, _, files in os.walk(tmp_path / "run"):
        for f in files:
            if not f.endswith(".tar"):
                assert "sk-ant-" not in open(os.path.join(root, f), errors="replace").read()
