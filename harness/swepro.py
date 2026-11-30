"""SWE-bench Pro tasks on the Docker backend (docker_env.py). AI-assisted (Claude).

    python -m harness.swepro list
    python -m harness.swepro run --task ansible-40ade1f8 --fake-script gold --checkpoints 2 4 --branch-steps 2 --repeats 1
    python -m harness.swepro run --task ... --plan

Tasks: benchmark/swepro/tasks/<instance_id>/ (Harbor format, from Scale's SWE-bench Pro
v2), pointed at our native arm64 images (benchmark/swepro/native/HARD30_BUILD.md). Each
task was validated before use: the reference fix gives reward 1, the untouched repo 0.

Grading (never in an agent's container, never visible to it):
- held-out: a fresh container restored to the graded state, with tests/ copied to
  /tests, runs Scale's own tests/test.sh unchanged: it resets test files, applies the
  upstream test patch, runs run_script.sh on the selected tests, parses with parser.py,
  and passes when every FAIL_TO_PASS and PASS_TO_PASS test passed. Same script and
  network setting as the validation runs, so "solved" means what it meant there.
- visible: run_script.sh + parser.py on the agent's files as they are (its own test
  edits included, no test patch), for the selected tests whose files exist in the
  original repo. These are tests the agent could find and run itself; the upstream
  test patch's new tests are not among them. all_passed = at least one test ran and
  none failed or errored. Same rule as the issue tasks (benchmark/issues.py).
- Go images: grading containers share a per-image build cache volume, so repeated
  compiles of the same packages are fast. Agent containers never mount it (it holds
  compiled held-out tests).
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import shlex
import sys
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import config as hconfig
from .agent import BranchAgent
from .docker_env import (BASE_STATE, Container, DockerEnvironment, DockerStore, TemplateEnvironment,
                         docker, remove_run_containers)
from .ledger import RATE_KEYS, Ledger, SharedSpendLog, SpendLog, tiers
from .models import FAKE_MODEL, make_model
from .run import REPO_ROOT, TaskRun, bmanifest, code_revision, plan

SWEPRO_DIR = REPO_ROOT / "benchmark" / "swepro"
TASKS_DIR = SWEPRO_DIR / "tasks"
TASK_LIST = SWEPRO_DIR / "hard30.csv"
RESTORE_SEMANTICS = (
    "Files: the overlay of /app relative to the image (files newer than the container start, "
    "tracked files git reports modified, tracked files deleted), except node_modules/, __pycache__/, "
    "*.pyc and untracked files over max_file_bytes (listed per state). History: the exact message "
    "list. Inner .git: the image's, never checkpointed. Outside /app and processes: not kept "
    "(a restore starts a fresh container). See harness/docker_env.py.")


def _list(v) -> list[str]:
    if isinstance(v, list):
        return v
    try:
        return json.loads(v)
    except (json.JSONDecodeError, TypeError):
        return ast.literal_eval(v) if v else []


@dataclass(frozen=True)
class SweProTask:
    instance_id: str
    repo: str
    lang: str
    split: str
    kind: str = "swepro"

    @property
    def dir(self) -> Path:
        return TASKS_DIR / self.instance_id

    @property
    def image(self) -> str:
        with open(self.dir / "task.toml", "rb") as f:
            return tomllib.load(f)["environment"]["docker_image"]

    @property
    def id(self) -> str:   # short id: the image tag's name, e.g. ansible-40ade1f8
        return self.image.split("/")[-1].split(":")[0]

    def prompt(self, variant: str = "base") -> str:
        if variant != "base":
            raise ValueError("SWE-bench Pro tasks have one prompt")
        return (self.dir / "instruction.md").read_text().strip()

    def tests_config(self) -> dict:
        c = json.loads((self.dir / "tests" / "config.json").read_text())
        return {"fail_to_pass": _list(c.get("fail_to_pass")), "pass_to_pass": _list(c.get("pass_to_pass")),
                "selected": _list(c.get("selected_test_files_to_run"))}


def load_tasks(split: str | None = None) -> list[SweProTask]:
    with open(TASK_LIST) as f:
        rows = list(csv.DictReader(f))
    tasks = [SweProTask(r["instance_id"], r["repo"], r["lang"], r["split"]) for r in rows]
    tasks = [t for t in tasks if t.dir.exists()]       # dropped tasks have no folder
    return [t for t in tasks if split is None or t.split == split]


def find_task(key: str) -> SweProTask:
    for t in load_tasks():
        if key in (t.id, t.instance_id):
            return t
    raise SystemExit(f"unknown SWE-bench Pro task {key}")


# --- grading -------------------------------------------------------------------

def _path_of(test_id: str) -> str | None:
    """File part of a pytest/jest/mocha test id, or None for Go-style test names."""
    head = test_id.split("::")[0].split(" | ")[0].strip()
    return head if "/" in head or "." in head.split("/")[-1] else None


def visible_tests(store: DockerStore, task: SweProTask) -> list[str]:
    """Selected tests the agent could run itself: those whose file exists in the original repo."""
    sel = task.tests_config()["selected"]
    paths = sorted({p for p in map(_path_of, sel) if p})
    # Go-style names (TestX or TestX/sub): visible if `func TestX(` is in an existing _test.go file.
    funcs = sorted({t.split("/")[0] for t in sel if _path_of(t) is None})
    c = store.container("visible-probe")
    try:
        out = c.sh("".join(f"[ -e {shlex.quote(p)} ] && echo P:{shlex.quote(p)}\n" for p in paths)
                   + "".join(f"git grep -q -F {shlex.quote('func ' + f + '(')} -- '*_test.go' && echo F:{f}\n"
                             for f in funcs) + "true", timeout=600)
    finally:
        c.remove()
    found = set(out.splitlines())
    return [t for t in sel if (f"P:{_path_of(t)}" if _path_of(t) else f"F:{t.split('/')[0]}") in found]


def _counts(results: dict) -> dict:
    counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    for t in results.get("tests", []):
        s = str(t.get("status", "")).upper()
        k = "passed" if s == "PASSED" else "skipped" if s == "SKIPPED" else "error" if s == "ERROR" else "failed"
        counts[k] += 1
    return counts


def _read_json(c: Container, path: str) -> dict:
    try:
        return json.loads(c.sh(f"cat {path}", check=True) or "{}")
    except (RuntimeError, json.JSONDecodeError):
        return {}


def _go_cache(task: SweProTask) -> dict:
    return {f"cs238-gocache-{task.id}": "/root/.cache/go-build"} if task.lang == "go" else {}


def visible(store: DockerStore, state: str, task: SweProTask, tests: list[str], *, timeout: int,
            output_chars: int) -> dict:
    t0 = time.monotonic()
    if not tests:
        return {"counts": _counts({}), "failing": [], "collected": False, "all_passed": False, "exit_code": None,
                "timed_out": False, "output_tail": "(no visible tests for this task)", "seconds": 0.0}
    c = store.restore(state, "grade-visible", volumes=_go_cache(task))   # no network, like the agent
    try:
        docker("exec", c.name, "mkdir", "-p", "/cs238_visible")
        for f in ("run_script.sh", "parser.py"):
            docker("cp", str(task.dir / "tests" / f), f"{c.name}:/cs238_visible/{f}")
        arg = shlex.quote(",".join(tests))
        script = (f"cd /app; timeout -s KILL {timeout} bash /cs238_visible/run_script.sh {arg} "
                  "> /tmp/cs238_v.out 2> /tmp/cs238_v.err; echo \"CS238_EXIT=$?\"; "
                  "python3 /cs238_visible/parser.py /tmp/cs238_v.out /tmp/cs238_v.err /tmp/cs238_v.json >/dev/null 2>&1; "
                  "tail -c 20000 /tmp/cs238_v.out; echo; tail -c 6000 /tmp/cs238_v.err")
        out = c.sh(script, timeout=timeout + 120, check=False)
        exit_code = int(out.split("CS238_EXIT=", 1)[1].split()[0]) if "CS238_EXIT=" in out else None
        results = _read_json(c, "/tmp/cs238_v.json")
    finally:
        c.remove()
    counts = _counts(results)
    failing = sorted(t["name"] for t in results.get("tests", []) if str(t.get("status")).upper() in ("FAILED", "ERROR"))
    tail = out.split("CS238_EXIT=", 1)[-1].split("\n", 1)[-1]
    return {"counts": counts, "failing": failing[:50], "collected": counts["passed"] + counts["failed"] + counts["error"] > 0,
            "all_passed": counts["passed"] > 0 and counts["failed"] == 0 and counts["error"] == 0,
            "exit_code": exit_code, "timed_out": exit_code == 137, "output_tail": tail[-output_chars:],
            "seconds": round(time.monotonic() - t0, 2)}


def heldout(store: DockerStore, state: str, task: SweProTask, *, timeout: int) -> dict:
    """Scale's tests/test.sh, unchanged, on a fresh copy of the state (see module docstring)."""
    t0 = time.monotonic()
    cfg = task.tests_config()
    c = store.restore(state, "grade-heldout", network="bridge", volumes=_go_cache(task))
    try:
        docker("cp", str(task.dir / "tests") + "/.", f"{c.name}:/tests")
        out = c.sh(f"timeout -s KILL {timeout} bash /tests/test.sh; echo \"CS238_EXIT=$?\"",
                   timeout=timeout + 120, check=False)
        exit_code = int(out.split("CS238_EXIT=", 1)[1].split()[0]) if "CS238_EXIT=" in out else None
        reward = c.sh("cat /logs/verifier/reward.txt", check=False).strip()
        results = _read_json(c, "/tmp/output.json")
    finally:
        c.remove()
    passed = {t.get("name") for t in results.get("tests", []) if str(t.get("status")).upper() == "PASSED"}
    f2p, p2p = set(cfg["fail_to_pass"]), set(cfg["pass_to_pass"])
    solved = reward == "1"
    return {"all_passed": solved, "reward": reward, "exit_code": exit_code, "timed_out": exit_code == 137,
            "fail_to_pass": {"passed": len(f2p & passed), "total": len(f2p)},
            "pass_to_pass": {"passed": len(p2p & passed), "total": len(p2p)},
            "missing": sorted((f2p | p2p) - passed)[:20], "counts": _counts(results),
            "output_tail": out[-3000:], "seconds": round(time.monotonic() - t0, 2),
            # the RefactorBench keys the reports read
            "all_passed_original": solved, "all_passed_fixed": solved}


# --- the run -------------------------------------------------------------------

class DockerTaskRun(TaskRun):
    """TaskRun with containers for workspaces and SWE-bench Pro grading."""
    task_kind = "swepro"
    section = "swepro"       # config table with cpus, memory, grade_timeout_s

    def __init__(self, task: SweProTask, cfg: dict, out_dir: Path, *, run_id: str, script_for=None,
                 repeats: int | None = None, base_only: bool = False, checkpoints_from: Path | None = None,
                 spend: SpendLog | None = None):
        p = cfg["prompts"]
        cfg = dict(cfg, prompts=dict(p, environment_note=p["environment_note_swepro"], reset_note=p["reset_note_swepro"]))
        self.task, self.cfg, self.out, self.run_id = task, cfg, out_dir, run_id
        self.checkpoints_from = Path(checkpoints_from) if checkpoints_from else None
        self.kind = self.task_kind
        self.templates = hconfig.templates(cfg)
        self.sched = dict(cfg["schedule"], **({"repeats": repeats} if repeats else {}))
        self.variant, self.base_only = "base", base_only
        self.extra_arms = list(self.sched.get("extra_arms", []))
        if self.checkpoints_from and not self.extra_arms:
            raise ValueError("checkpoints_from needs [schedule] extra_arms")
        self.prompt = task.prompt()
        self.script_for = script_for
        sw = cfg.get(self.section, {})
        out_dir.mkdir(parents=True, exist_ok=True)
        self.store = DockerStore(out_dir / "states", task.image, run_id=run_id,
                                 max_file_bytes=sw.get("max_file_bytes", 5_000_000),
                                 cpus=sw.get("cpus", 2.0), memory=sw.get("memory", "8g"),
                                 platform=getattr(task, "platform", ""), prune=getattr(task, "prune", ()))
        self.base_commit = BASE_STATE
        self.grade_timeout = sw.get("grade_timeout_s", 3000)
        self.visible_args = self._visible_tests()
        probe = self.store.container("uname")
        try:
            self.uname = probe.uname()
        finally:
            probe.remove()
        w, b = cfg["worker"], cfg["budget"]
        rates = cfg["prices"].get(w["model"]) or {}
        paid = any(t[k] for t in tiers(rates) for k in RATE_KEYS) if rates else False
        if paid and spend is None:
            spend = SpendLog(REPO_ROOT / b["cumulative_ledger"], max_total_calls=b["max_total_calls"],
                             max_total_cost_usd=b["max_total_cost_usd"])
        self.spend = spend if paid else None   # batch: one SharedSpendLog for every task thread
        self.ledger = Ledger(out_dir / "ledger.jsonl", model=w["model"], prices=cfg["prices"],
                             max_calls=b["max_calls"], max_cost_usd=b["max_cost_usd"],
                             max_output_tokens=w["max_output_tokens"], spend=self.spend)
        self.timeout = self.sched["command_timeout_s"]
        self.out_chars = cfg["grading"]["visible_output_chars"]

    def _visible_tests(self) -> list[str]:
        return visible_tests(self.store, self.task)

    def _agent(self, branch: str, workspace) -> BranchAgent:
        script = self.script_for(branch) if self.script_for else None
        model = make_model(self.cfg, self.templates, script)
        env = DockerEnvironment(workspace, timeout=self.timeout) if isinstance(workspace, Container) \
            else TemplateEnvironment(self.uname)
        return BranchAgent(model, env, self.ledger, self.templates, run_id=self.run_id,
                           task_id=self.task.id, branch=branch)

    def _discard(self, workspace) -> None:
        workspace.remove()

    def _visible(self, commit: str) -> dict:
        return visible(self.store, commit, self.task, self.visible_args, timeout=1800, output_chars=self.out_chars)

    def _heldout(self, commit: str) -> dict:
        h = heldout(self.store, commit, self.task, timeout=self.grade_timeout)
        return {k: v for k, v in h.items() if k != "output_tail"}

    def _write_manifest(self) -> None:
        cfg = {k: v for k, v in self.cfg.items() if not k.startswith("_")}
        image_id = docker("image", "inspect", "-f", "{{.Id}}", self.task.image).stdout.decode().strip()
        m = {"run_id": self.run_id, "task_id": self.task.id, "instance_id": self.task.instance_id,
             "repo": self.task.repo, "lang": self.task.lang, "split": self.task.split, "task_kind": self.kind,
             "image": self.task.image, "image_id": image_id, "prompt": self.prompt,
             "visible_tests": self.visible_args, "base_only": self.base_only, "extra_arms": self.extra_arms,
             "checkpoints_from": str(self.checkpoints_from) if self.checkpoints_from else None,
             "schedule": self.sched, "config": cfg, "config_path": self.cfg["_path"], "code": code_revision(),
             "restore_semantics": RESTORE_SEMANTICS, "container_uname": self.uname,
             "mini_swe_agent": __import__("minisweagent").__version__, "started": time.time()}
        (self.out / "manifest.json").write_text(json.dumps(m, indent=2))

    def run(self) -> dict:
        try:
            return super().run()
        finally:
            remove_run_containers(self.run_id)


# --- CLI -----------------------------------------------------------------------

def _gold_script(task: SweProTask, at_step: int = 2):
    """Fake model: apply the reference fix at `at_step` of the base trajectory; branches just look around."""
    patch = (task.dir / "solution" / "gold_patch.diff").read_text()
    apply = f"git apply --whitespace=nowarn - <<'CS238_PATCH_EOF'\n{patch}\nCS238_PATCH_EOF\ngit status --short | head"
    def script_for(branch):
        if branch == "base":
            return ["git status --short | head -3"] * (at_step - 1) + [apply] + ["git diff --stat | tail -1"] * 50
        return ["git diff --stat | tail -1", "ls | head -3"] * 50
    return script_for


def batch(cfg: dict, tasks: list[SweProTask], runs_dir: Path, *, jobs: int, stage: str, script_maker=None,
          repeats: int | None = None, base_only: bool = False, run_cls=None) -> list[dict]:
    """Run several tasks at once, one thread each (containers do the work; threads mostly wait).

    Paid calls from every thread go through one SharedSpendLog, so the cumulative caps hold.
    A task whose summary.json says "complete" is skipped; an unfinished one is moved
    aside (its calls stay in the spend log) and run again from the start.
    """
    import copy  # noqa: PLC0415
    from concurrent.futures import ThreadPoolExecutor  # noqa: PLC0415
    w, b = cfg["worker"], cfg["budget"]
    rates = cfg["prices"].get(w["model"]) or {}
    paid = any(t[k] for t in tiers(rates) for k in RATE_KEYS) if rates else False
    spend = SharedSpendLog(REPO_ROOT / b["cumulative_ledger"], max_total_calls=b["max_total_calls"],
                           max_total_cost_usd=b["max_total_cost_usd"]) if paid else None
    runs_dir.mkdir(parents=True, exist_ok=True)
    log = runs_dir / "batch.jsonl"

    def one(task: SweProTask) -> dict:
        out = runs_dir / task.id
        done = out / "summary.json"
        if done.exists() and json.loads(done.read_text()).get("status") == "complete":
            return {"task": task.id, "status": "complete", "skipped": True}
        if out.exists():
            out.rename(out.with_name(f"{task.id}.partial-{time.strftime('%Y%m%d-%H%M%S')}"))
        t0 = time.time()
        try:
            summary = (run_cls or DockerTaskRun)(task, copy.deepcopy(cfg), out, run_id=f"{stage}-{task.id}",
                                    script_for=script_maker(task) if script_maker else None, repeats=repeats,
                                    base_only=base_only, spend=spend).run()
            row = {"task": task.id, "status": summary["status"], "ledger": summary["ledger"]}
        except Exception as e:   # one broken task must not stop the others
            row = {"task": task.id, "status": f"error: {type(e).__name__}: {e}"[:500]}
        row["minutes"] = round((time.time() - t0) / 60, 1)
        with log.open("a") as f:
            f.write(json.dumps(row) + "\n")
        print(json.dumps(row), flush=True)
        return row

    try:
        with ThreadPoolExecutor(max_workers=jobs) as ex:
            return list(ex.map(one, tasks))
    finally:
        if spend:
            spend.release()


def _noop_script(branch: str) -> list[str]:
    return ["git status --short | head", "ls | head -5"] * 50


def _overrides(cfg: dict, args) -> None:
    """Shorter schedules for fake runs (checking the plumbing without 220 steps per task)."""
    s = cfg["schedule"]
    if args.checkpoints:
        s["checkpoints"] = args.checkpoints
    if args.branch_steps:
        s["branch_steps"] = args.branch_steps
    if args.step_cap:
        s["step_cap"] = args.step_cap
    if (args.checkpoints or args.branch_steps or args.step_cap) and not args.fake_script:
        sys.exit("schedule overrides are for fake runs only")
    if args.max_output_tokens:   # Nov 28: rerun of tasks whose replies hit the 4096 limit (recorded in the manifest's config)
        cfg["worker"]["max_output_tokens"] = args.max_output_tokens


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    bt = sub.add_parser("batch")
    bt.add_argument("--stage", required=True, help="name of this collection; output goes to runs/swepro-<stage>/")
    bt.add_argument("--split", choices=["dev", "heldout"])
    bt.add_argument("--tasks", nargs="*", help="short ids (default: every task in the split)")
    bt.add_argument("--jobs", type=int, default=4)
    bt.add_argument("--runs-dir", type=Path)
    bt.add_argument("--config", type=Path, default=hconfig.DEFAULT_CONFIG)
    bt.add_argument("--repeats", type=int)
    bt.add_argument("--base-only", action="store_true")
    bt.add_argument("--fake-script", choices=["noop", "gold"])
    bt.add_argument("--checkpoints", type=int, nargs="+")
    bt.add_argument("--branch-steps", type=int)
    bt.add_argument("--step-cap", type=int)
    bt.add_argument("--max-output-tokens", type=int, help="override [worker] max_output_tokens")
    bt.add_argument("--plan", action="store_true", help="print the plan and exit (no model calls)")
    bt.add_argument("--approved-plan", action="store_true", help="required for real model calls")
    r = sub.add_parser("run")
    r.add_argument("--task", required=True)
    r.add_argument("--config", type=Path, default=hconfig.DEFAULT_CONFIG)
    r.add_argument("--run-id")
    r.add_argument("--out", type=Path)
    r.add_argument("--repeats", type=int)
    r.add_argument("--checkpoints", type=int, nargs="+", help="override [schedule] checkpoints (fake runs)")
    r.add_argument("--branch-steps", type=int)
    r.add_argument("--step-cap", type=int)
    r.add_argument("--base-only", action="store_true")
    r.add_argument("--fake-script", choices=["noop", "gold"], help="scripted model (no API)")
    r.add_argument("--max-output-tokens", type=int, help="override [worker] max_output_tokens")
    r.add_argument("--plan", action="store_true")
    r.add_argument("--approved-plan", action="store_true", help="required for real model calls")
    args = ap.parse_args()

    if args.cmd == "list":
        for t in load_tasks():
            print(f"{t.id:28} {t.split:8} {t.lang:7} {t.instance_id}")
        return
    cfg = hconfig.load(args.config)
    if args.cmd == "batch":
        _overrides(cfg, args)
        tasks = [t for t in load_tasks(args.split) if not args.tasks or t.id in args.tasks]
        if args.tasks and len(tasks) != len(set(args.tasks)):
            sys.exit(f"unknown task ids: {sorted(set(args.tasks) - {t.id for t in tasks})}")
        if args.plan:
            print(json.dumps({"tasks": [t.id for t in tasks],
                              "plan": plan(cfg, n_tasks=len(tasks), base_only=args.base_only)}, indent=1))
            return
        if args.fake_script:
            cfg["worker"]["model"] = FAKE_MODEL
            maker = _gold_script if args.fake_script == "gold" else (lambda t: _noop_script)
        elif not args.approved_plan:
            sys.exit("real model calls need an approved plan: pass --approved-plan only once the team has approved it")
        else:
            maker = None
        runs_dir = args.runs_dir or REPO_ROOT / "runs" / f"swepro-{args.stage}"
        p = plan(cfg, n_tasks=len(tasks), base_only=args.base_only)
        print(json.dumps({"tasks": [t.id for t in tasks], "plan": p, "runs_dir": str(runs_dir)}, indent=1), flush=True)
        batch(cfg, tasks, runs_dir, jobs=args.jobs, stage=args.stage, script_maker=maker, repeats=args.repeats,
              base_only=args.base_only)
        return
    _overrides(cfg, args)
    if args.plan:
        print(json.dumps(plan(cfg, base_only=args.base_only), indent=2))
        return
    task = find_task(args.task)
    if args.fake_script:
        cfg["worker"]["model"] = FAKE_MODEL
        script_for = _gold_script(task) if args.fake_script == "gold" else _noop_script
    elif not args.approved_plan:
        sys.exit("real model calls need an approved plan: pass --approved-plan only once the team has approved it")
    else:
        script_for = None
    run_id = args.run_id or time.strftime("%Y%m%d-%H%M%S") + f"-{task.id}"
    out = args.out or bmanifest.cache_dir() / "runs" / "swepro" / run_id
    summary = DockerTaskRun(task, cfg, out, run_id=run_id, script_for=script_for, repeats=args.repeats,
                            base_only=args.base_only).run()
    print(json.dumps(summary, indent=2))
    print(f"output: {out}")


if __name__ == "__main__":
    main()
