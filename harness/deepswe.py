"""DeepSWE tasks on the Docker backend. AI-assisted (Claude), Nov 29.

    python -m harness.deepswe list
    python -m harness.deepswe batch --stage full --jobs 3 --plan
    python -m harness.deepswe batch --stage dry --tasks abs-module-cache-flags --fake-script gold \
        --checkpoints 2 4 --branch-steps 2 --step-cap 6 --repeats 1

Tasks: benchmark/deepswe/tasks/<task_id>/ (Harbor format, copied from
github.com/datacurve-ai/deep-swe at 0b9fabb, Apache-2.0). The images are amd64 only, so
containers run under emulation. Each task passed the free check first
(benchmark/deepswe/oracle.sh: reference fix reward 1, empty patch reward 0).

Same runner, actions and checkpointing as harness/swepro.py. Differences:
- Settings: pilot.toml's [deepswe] table is laid over [worker], [schedule] and [budget]
  (longer schedule: these tasks take 18 to 64 steps in the base-only screen).
- No visible tests: DeepSWE ships none, so every visible result is the
  "(no visible tests for this task)" marker.
- Held-out grading: the state is restored in one container to get its patch against the
  base commit (`git add -A; git diff --binary --cached BASE`, so uncommitted work counts;
  DeepSWE itself grades committed work only). The patch is then graded by the task's own
  tests/test.sh in a pristine container with no network, as in the screen. Solved =
  reward 1 in /logs/verifier/reward.json.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import config as hconfig
from .docker_env import BASE_STATE, docker
from .models import FAKE_MODEL
from .run import REPO_ROOT, plan
from .swepro import DockerTaskRun, _noop_script, _overrides, batch, visible

DEEPSWE_DIR = REPO_ROOT / "benchmark" / "deepswe"
TASKS_DIR = DEEPSWE_DIR / "tasks"
TASK_LIST = DEEPSWE_DIR / "screen_tasks.txt"
PRUNE = {"rust": ("target",)}   # build output left out of checkpoints, like node_modules


@dataclass(frozen=True)
class DeepSweTask:
    instance_id: str
    kind: str = "deepswe"
    split: str = "dev"
    platform: str = "linux/amd64"

    @property
    def id(self) -> str:
        return self.instance_id

    @property
    def dir(self) -> Path:
        return TASKS_DIR / self.instance_id

    @property
    def toml(self) -> dict:
        with open(self.dir / "task.toml", "rb") as f:
            return tomllib.load(f)

    @property
    def image(self) -> str:
        return self.toml["environment"]["docker_image"]

    @property
    def base_commit(self) -> str:
        return self.toml["metadata"]["base_commit_hash"]

    @property
    def lang(self) -> str:
        return self.toml["metadata"]["language"]

    @property
    def repo(self) -> str:
        return self.toml["metadata"]["repository_url"]

    @property
    def prune(self) -> tuple[str, ...]:
        return PRUNE.get(self.lang, ())

    def prompt(self, variant: str = "base") -> str:
        return (self.dir / "instruction.md").read_text().strip()


def load_tasks() -> list[DeepSweTask]:
    ids = [l.split()[0] for l in TASK_LIST.read_text().splitlines() if l.strip()]
    return [DeepSweTask(i) for i in ids if (TASKS_DIR / i).exists()]


def heldout(store, state: str, task: DeepSweTask, *, timeout: int) -> dict:
    t0 = time.monotonic()
    if state == BASE_STATE:
        patch = b""
    else:
        c = store.restore(state, "grade-patch")
        try:
            patch = docker("exec", "-w", "/app", c.name, "bash", "-c",
                           "git config --global --add safe.directory /app; git add -A >/dev/null 2>&1; "
                           f"git diff --binary --cached {task.base_commit}", timeout=900).stdout
        finally:
            c.remove()
    c = store.container("grade-heldout")
    try:
        docker("cp", str(task.dir / "tests") + "/.", f"{c.name}:/tests")
        docker("exec", "-i", c.name, "bash", "-c",
               "mkdir -p /logs/artifacts /logs/verifier && cat > /logs/artifacts/model.patch", input=patch)
        out = c.sh(f"timeout -s KILL {timeout} bash -lc 'bash /tests/test.sh'; echo \"CS238_EXIT=$?\"",
                   timeout=timeout + 120, check=False)
        exit_code = int(out.split("CS238_EXIT=", 1)[1].split()[0]) if "CS238_EXIT=" in out else None
        raw = c.sh("cat /logs/verifier/reward.json 2>/dev/null || cat /logs/verifier/reward.txt", check=False).strip()
    finally:
        c.remove()
    try:
        r = json.loads(raw)
        r = r if isinstance(r, dict) else {"reward": r}
    except json.JSONDecodeError:
        r = {"reward": raw}
    solved = str(r.get("reward")) == "1"
    return {"all_passed": solved, "reward": r.get("reward"), "exit_code": exit_code, "timed_out": exit_code == 137,
            "fail_to_pass": {"passed": r.get("f2p_passed", 0), "total": r.get("f2p_total", 0)},
            "pass_to_pass": {"passed": r.get("p2p_passed", 0), "total": r.get("p2p_total", 0)},
            "verifier": {k: v for k, v in r.items() if not isinstance(v, (list, dict))},
            "patch_lines": patch.count(b"\n"), "output_tail": out[-3000:],
            "seconds": round(time.monotonic() - t0, 2),
            "all_passed_original": solved, "all_passed_fixed": solved}


class DeepSweTaskRun(DockerTaskRun):
    task_kind = "deepswe"
    section = "deepswe"

    def _visible_tests(self) -> list[str]:
        return []

    def _visible(self, commit: str) -> dict:
        return visible(self.store, commit, self.task, [], timeout=0, output_chars=self.out_chars)

    def _heldout(self, commit: str) -> dict:
        h = heldout(self.store, commit, self.task, timeout=self.grade_timeout)
        return {k: v for k, v in h.items() if k != "output_tail"}


def _gold_script(task: DeepSweTask, at_step: int = 2):
    """Fake model: apply the reference fix at `at_step` of the base trajectory."""
    patch = (task.dir / "solution" / "solution.patch").read_text()
    apply = f"git apply --whitespace=nowarn - <<'CS238_PATCH_EOF'\n{patch}\nCS238_PATCH_EOF\ngit status --short | head"
    def script_for(branch):
        if branch == "base":
            return ["git status --short | head -3"] * (at_step - 1) + [apply] + ["git diff --stat | tail -1"] * 100
        return ["git diff --stat | tail -1", "ls | head -3"] * 100
    return script_for


def settings(cfg: dict) -> dict:
    """pilot.toml with the [deepswe] worker, schedule and budget entries laid over it."""
    d = cfg.get("deepswe", {})
    for table in ("worker", "schedule", "budget"):
        cfg[table] = {**cfg[table], **d.get(table, {})}
    return cfg


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    bt = sub.add_parser("batch")
    bt.add_argument("--stage", required=True, help="output goes to runs/deepswe-<stage>/")
    bt.add_argument("--tasks", nargs="*")
    bt.add_argument("--jobs", type=int, default=3)
    bt.add_argument("--runs-dir", type=Path)
    bt.add_argument("--config", type=Path, default=hconfig.DEFAULT_CONFIG)
    bt.add_argument("--repeats", type=int)
    bt.add_argument("--base-only", action="store_true")
    bt.add_argument("--fake-script", choices=["noop", "gold"])
    bt.add_argument("--checkpoints", type=int, nargs="+")
    bt.add_argument("--branch-steps", type=int)
    bt.add_argument("--step-cap", type=int)
    bt.add_argument("--max-output-tokens", type=int)
    bt.add_argument("--plan", action="store_true")
    bt.add_argument("--approved-plan", action="store_true", help="required for real model calls")
    args = ap.parse_args()
    if args.cmd == "list":
        for t in load_tasks():
            print(f"{t.id:50} {t.lang}")
        return
    cfg = settings(hconfig.load(args.config))
    _overrides(cfg, args)
    tasks = [t for t in load_tasks() if not args.tasks or t.id in args.tasks]
    if args.tasks and len(tasks) != len(set(args.tasks)):
        sys.exit(f"unknown task ids: {sorted(set(args.tasks) - {t.id for t in tasks})}")
    p = plan(cfg, n_tasks=len(tasks), base_only=args.base_only)
    runs_dir = args.runs_dir or REPO_ROOT / "runs" / f"deepswe-{args.stage}"
    print(json.dumps({"tasks": [t.id for t in tasks], "plan": p, "schedule": cfg["schedule"],
                      "runs_dir": str(runs_dir)}, indent=1), flush=True)
    if args.plan:
        return
    if args.fake_script:
        cfg["worker"]["model"] = FAKE_MODEL
        maker = _gold_script if args.fake_script == "gold" else (lambda t: _noop_script)
    elif not args.approved_plan:
        sys.exit("real model calls need an approved plan: pass --approved-plan")
    else:
        maker = None
    batch(cfg, tasks, runs_dir, jobs=args.jobs, stage=f"deepswe-{args.stage}", script_maker=maker,
          repeats=args.repeats, base_only=args.base_only, run_cls=DeepSweTaskRun)


if __name__ == "__main__":
    main()
