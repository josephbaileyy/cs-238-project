"""Run one task: base trajectory, checkpoints, every action branch, grading (issue #6).

    python -m harness.run --task rename-lookup-dict-dict-lookup --fake-script noop
    python -m harness.run --task ... --plan          # print the call budget, call nothing

Real model calls additionally need the API key in the environment, non-zero caps
in the config, a price entry for the model, and --approved-plan (#8 adds the
approved dry-run plan; until then real runs are refused).

Output directory (default $CS238_CACHE/runs/<run_id>/):
  manifest.json        config, versions, code revision, restore semantics
  ledger.jsonl         one line per model call
  checkpoints/*.json   files commit + full message history + visible tests per checkpoint
  trajectories/*.json  mini-SWE-agent trajectory per branch
  outcomes.jsonl       one row per (decision point, action, repeat)
  store.git            every checkpoint's and branch end state's files
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import actions, config as hconfig, grade, store as hstore
from .agent import BranchAgent
from .ledger import RATE_KEYS, BudgetExceeded, Ledger, SpendLog, tiers
from .models import FAKE_MODEL, make_model
from .sandbox import SandboxEnvironment

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "benchmark"))
import manifest as bmanifest  # noqa: E402

RESTORE_SEMANTICS = (
    "Files: everything in /workspace except .git (ignored files included), from the "
    "checkpoint commit. History: the exact message list at the checkpoint. Inner .git: "
    "recreated at the original commit. Shell state: none (each command is a fresh process).")


def code_revision() -> dict:
    def g(*a):
        return subprocess.run(["git", *a], cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()
    return {"commit": g("rev-parse", "HEAD"), "dirty": bool(g("status", "--porcelain", "harness", "benchmark"))}


def plan(cfg: dict, n_tasks: int = 1, base_only: bool = False) -> dict:
    """Upper bound on model calls for n tasks, assuming every branch uses all its steps.

    At the first decision point rollback reuses restart, so it has three distinct
    rollout actions. At every decision point but the last, continue's repeat 0 is the
    base trajectory's own next segment, so it costs nothing extra.
    """
    s = cfg["schedule"]
    n_cp, reps = len(s["checkpoints"]), s["repeats"]
    base = max(s["checkpoints"])                       # base trajectory runs to the last decision point
    n_branches = n_cp * len(actions.ROLLOUT_ACTIONS) * reps
    n_branches -= reps                                 # rollback at the first decision point = restart
    if s["checkpoints"][1:] and s["checkpoints"][1] - s["checkpoints"][0] == s["branch_steps"]:
        n_branches -= n_cp - 1                         # continue repeat 0 = base segment
    if base_only:
        n_branches = 0
    per_task = base + n_branches * s["branch_steps"]
    extra = 0 if base_only else extra_arm_max_calls(s)
    return {"per_task_max_calls": per_task + extra, "branches_per_task": n_branches,
            "extra_arm_max_calls": extra, "tasks": n_tasks, "max_calls": (per_task + extra) * n_tasks}


def extra_arm_max_calls(s: dict) -> int:
    """Upper bound on restart_full calls per task: each decision point gets the rest of the
    step cap unless that equals branch_steps (then restart is reused). Decision points are
    a prefix of the scheduled ones, possibly followed by one early point (a submission one
    step after the last scheduled point is the worst case), so take the worst such path."""
    if "restart_full" not in s.get("extra_arms", []):
        return 0
    def runs(step):
        left = s["step_cap"] - step
        return left if left > s["branch_steps"] else 0
    cps, worst = s["checkpoints"], 0
    for k in range(len(cps) + 1):
        prev = cps[k - 1] if k else 0
        early = runs(prev + 1) if k < len(cps) and prev + 1 < cps[k] else 0
        worst = max(worst, sum(runs(c) for c in cps[:k]) + early)
    return s["repeats"] * worst


class TaskRun:
    def __init__(self, task, cfg: dict, out_dir: Path, *, run_id: str, variant: str = "base",
                 visible_args: list[str] | None = None, script_for=None, repeats: int | None = None,
                 base_only: bool = False, checkpoints_from: Path | None = None):
        self.task, self.cfg, self.out, self.run_id = task, cfg, out_dir, run_id
        # Extra-arm-only mode: take the decision points from a finished run's saved
        # checkpoints and run only the [schedule] extra_arms there (no base trajectory,
        # no stop or rollout rows). Used to add restart_full to runs made before it existed.
        self.checkpoints_from = Path(checkpoints_from) if checkpoints_from else None
        self.kind = getattr(task, "kind", "refactorbench")   # refactorbench | combined | issue
        if self.kind == "issue":   # the repo layout differs from RefactorBench's src/ layout
            cfg = dict(cfg, prompts=dict(cfg["prompts"], environment_note=cfg["prompts"]["environment_note_issue"]))
            self.cfg = cfg
        self.templates = hconfig.templates(cfg)
        self.sched = dict(cfg["schedule"], **({"repeats": repeats} if repeats else {}))
        self.variant = variant
        self.base_only = base_only   # #8 stage 1: base trajectory + graded checkpoints, no branches
        self.extra_arms = list(self.sched.get("extra_arms", []))
        unknown = set(self.extra_arms) - set(actions.EXTRA_ARMS)
        if unknown:
            raise ValueError(f"unknown extra arms {sorted(unknown)}")
        if self.checkpoints_from and not self.extra_arms:
            raise ValueError("checkpoints_from needs [schedule] extra_arms")
        self.prompt = task.prompt(variant)
        self.spec = bmanifest.spec_for(task)   # tests.toml / combined.toml / issues.py
        self.visible_args = visible_args or self.spec["visible"]
        self.script_for = script_for          # branch name -> script (fake model only)
        snapshot, self.venv, self.base_commit = bmanifest.task_env(task)
        out_dir.mkdir(parents=True, exist_ok=True)
        self.store = hstore.CheckpointStore(out_dir / "store.git", snapshot, self.base_commit)
        # Held-out grading re-runs the visible tests with the reference's test files.
        self.reference_commit = grade.commit_from_patch(self.store, self.spec["reference_patch"],
                                                        out_dir / "ws" / "_reference", "reference")
        # Issue tasks: the upstream test patch, applied only in grading copies.
        self.tests_commit = grade.commit_from_patch(self.store, self.spec["tests_patch"], out_dir / "ws" / "_tests",
                                                    "tests") if self.kind == "issue" else None
        w, b = cfg["worker"], cfg["budget"]
        rates = cfg["prices"].get(w["model"]) or {}
        paid = any(t[k] for t in tiers(rates) for k in RATE_KEYS) if rates else False
        # Paid calls also go through the repo-wide SpendLog (held locked while we run).
        self.spend = SpendLog(REPO_ROOT / b["cumulative_ledger"], max_total_calls=b["max_total_calls"],
                              max_total_cost_usd=b["max_total_cost_usd"]) if paid else None
        self.ledger = Ledger(out_dir / "ledger.jsonl", model=w["model"], prices=cfg["prices"],
                             max_calls=b["max_calls"], max_cost_usd=b["max_cost_usd"],
                             max_output_tokens=w["max_output_tokens"], spend=self.spend)
        self.timeout = self.sched["command_timeout_s"]
        self.out_chars = cfg["grading"]["visible_output_chars"]

    # --- pieces -------------------------------------------------------------

    def _agent(self, branch: str, workspace: Path) -> BranchAgent:
        script = self.script_for(branch) if self.script_for else None
        model = make_model(self.cfg, self.templates, script)
        env = SandboxEnvironment(workspace=workspace, venv=self.venv, timeout=self.timeout)
        return BranchAgent(model, env, self.ledger, self.templates, run_id=self.run_id,
                           task_id=self.task.id, branch=branch)

    def _discard(self, workspace) -> None:
        shutil.rmtree(workspace)

    def _visible(self, commit: str) -> dict:
        return grade.visible(self.store, commit, self.venv, self.visible_args, timeout=1800,
                             output_chars=self.out_chars, deselect=self.spec["deselect"])

    def _heldout(self, commit: str) -> dict:
        """Original checker, fixed checker and behavioral tests, recorded separately
        (team decision, Nov 2), so the paper can report success under both checkers.
        Combined tasks: every component graded on its own; solved = all components.
        Issue tasks: upstream FAIL_TO_PASS + PASS_TO_PASS (benchmark/issues.py)."""
        if self.kind == "issue":
            import issues  # noqa: PLC0415
            return issues.heldout(self.store, commit, self.venv, self.spec, self.tests_commit)
        if self.kind == "combined":
            return self._heldout_combined(commit)
        h = grade.heldout(self.store, commit, self.venv, checker_original=self.spec["checker_original"],
                          checker_fixed=self.spec["checker_fixed"], behavioral_dir=self.spec["behavioral_dir"],
                          behavioral_file=self.spec["behavioral_file"], groups=self.visible_args,
                          reference_commit=self.reference_commit, deselect=self.spec["deselect"])
        return {"checker_original": _summary(h["checker_original"]),
                "checker_fixed": _summary(h["checker_fixed"]),
                "checker_fixed_is_original": h["checker_fixed_is_original"],
                "behavioral": _summary(h["behavioral"]) | {"failing": h["behavioral"]["failing"][:10]},
                "all_passed_original": h["all_passed_original"], "all_passed_fixed": h["all_passed_fixed"]}

    def _heldout_combined(self, commit: str) -> dict:
        parts = {}
        for cid, sp in self.spec["components"].items():
            h = grade.heldout(self.store, commit, self.venv, checker_original=sp["checker_original"],
                              checker_fixed=sp["checker_fixed"], behavioral_dir=sp["behavioral_dir"],
                              behavioral_file=sp["behavioral_file"], groups=sp["visible"],
                              reference_commit=self.reference_commit, deselect=sp["deselect"])
            parts[cid] = {"all_passed_original": h["all_passed_original"], "all_passed_fixed": h["all_passed_fixed"],
                          "behavioral_failing": h["behavioral"]["failing"][:5]}
        n_fixed = sum(p["all_passed_fixed"] for p in parts.values())
        return {"components": parts, "parts_passed_fixed": n_fixed, "parts": len(parts),
                "parts_passed_original": sum(p["all_passed_original"] for p in parts.values()),
                "all_passed_original": all(p["all_passed_original"] for p in parts.values()),
                "all_passed_fixed": n_fixed == len(parts)}

    def _write_manifest(self) -> None:
        cfg = {k: v for k, v in self.cfg.items() if not k.startswith("_")}
        m = {"run_id": self.run_id, "task_id": self.task.id, "repo": self.task.repo, "task_kind": self.kind,
             "prompt_variant": self.variant, "prompt": self.prompt, "visible_args": self.visible_args,
             "base_only": self.base_only, "extra_arms": self.extra_arms,
             "checkpoints_from": str(self.checkpoints_from) if self.checkpoints_from else None,
             "schedule": self.sched, "config": cfg, "config_path": self.cfg["_path"],
             "code": code_revision(), "base_commit": self.base_commit,
             "reference_commit": self.reference_commit, "test_spec": {k: str(v) for k, v in self.spec.items()},
             "refactorbench_commit": bmanifest.load()["source"]["commit"],
             "restore_semantics": RESTORE_SEMANTICS, "python": platform.python_version(),
             "mini_swe_agent": __import__("minisweagent").__version__, "started": time.time()}
        (self.out / "manifest.json").write_text(json.dumps(m, indent=2))

    def _outcome(self, row: dict) -> None:
        with (self.out / "outcomes.jsonl").open("a") as f:
            f.write(json.dumps(row) + "\n")

    # --- the run ------------------------------------------------------------

    def base_trajectory(self) -> list[actions.Checkpoint]:
        ws = self.store.new_workspace(self.out / "ws" / "base")
        agent = self._agent("base", ws)
        messages = agent.initial_messages(self.prompt)
        start = actions.Checkpoint("start", 0, self.base_commit, messages, kind="start")
        start.visible = self._visible(self.base_commit)
        cps, step, parent = [start], 0, self.base_commit
        for target in self.sched["checkpoints"]:
            res = agent.run_steps(messages, target - step, first_step=step)
            step += res["steps_taken"]
            messages = agent.messages
            commit = self.store.snapshot(ws, parent, f"base step {step}", ref=f"refs/cs238/base/step-{step}")
            early = step < target   # the agent ended before the scheduled step
            kind = "fixed" if not early else "early_submit" if res["exit_status"] == "Submitted" else "early_exit"
            label = f"cp{target}" if not early else f"{kind.replace('_', '-')}@{step}"
            cp = actions.Checkpoint(label, step, commit, messages,
                                    submitted=res["exit_status"] == "Submitted", kind=kind,
                                    base_exit_status=res["exit_status"])
            cp.visible = self._visible(commit)
            cp.visible["inner_git"] = self.store.inner_git_state(ws)
            cp.save(self.out / "checkpoints" / f"{cp.label}.json")
            cps.append(cp)
            parent = commit
            if res["exit_status"] != "StepsExhausted":
                break   # submitted (or gave up) early: no later decision points
        agent.save(self.out / "trajectories" / "base.json")
        self._discard(ws)
        return cps

    def saved_checkpoints(self) -> list[actions.Checkpoint]:
        """Decision points of a finished run (plain or gzipped checkpoint files), in step order.
        Only label, step and kind are used: restart_full starts from this machine's original
        files, which every run of the task shares, so the saved commits are not needed."""
        import gzip  # noqa: PLC0415
        cps = []
        for f in (self.checkpoints_from / "checkpoints").glob("*.json*"):
            text = gzip.decompress(f.read_bytes()).decode() if f.suffix == ".gz" else f.read_text()
            cps.append(actions.Checkpoint(**json.loads(text)))
        if not cps:
            raise FileNotFoundError(f"no checkpoints in {self.checkpoints_from}")
        start = actions.Checkpoint("start", 0, self.base_commit, [], kind="start")
        return [start] + sorted(cps, key=lambda c: c.step)

    def extra_arm_branches(self, cps: list[actions.Checkpoint], i: int, tag: dict, template_agent) -> None:
        cp = cps[i]
        for arm in self.extra_arms:
            start = actions.build(arm, cps, i, task_prompt=self.prompt, agent=template_agent,
                                  templates=self.templates, store=self.store, output_chars=self.out_chars)
            steps = self.sched["step_cap"] - cp.step
            for r in range(self.sched["repeats"]):
                if steps <= self.sched["branch_steps"]:   # identical to restart: reuse its samples
                    self._outcome({**tag, "action": arm, "repeat": r, "reused_from": f"restart repeat {r}"})
                else:
                    self._run_branch(cp, start, r, tag, steps=steps)

    def branches(self, cps: list[actions.Checkpoint]) -> None:
        template_agent = self._agent("templates", self.out)  # renders prompts; never queried
        for i, cp in enumerate(cps[1:], start=1):
            tag = {"decision_point": cp.label, "decision_kind": cp.kind, "decision_step": cp.step}
            if self.checkpoints_from:
                self.extra_arm_branches(cps, i, tag, template_agent)
                continue
            self._outcome({**tag, "action": "stop", "repeat": 0,
                           "start_commit": cp.commit, "end_commit": cp.commit, "steps_taken": 0,
                           "exit_status": "Stopped", "submitted_at_checkpoint": cp.submitted,
                           "visible": _summary(cp.visible), "heldout": self._heldout(cp.commit)})
            if self.base_only:
                continue
            for action in actions.ROLLOUT_ACTIONS:
                start = actions.build(action, cps, i, task_prompt=self.prompt, agent=template_agent,
                                      templates=self.templates, store=self.store, output_chars=self.out_chars)
                for r in range(self.sched["repeats"]):
                    if start.equivalent_to:
                        self._outcome({**tag, "action": action, "repeat": r,
                                       "reused_from": f"{start.equivalent_to} repeat {r}"})
                    elif action == "continue" and r == 0 and self._base_segment_is_continue(cps, i):
                        self._reuse_base_segment(cps, i, tag)
                    else:
                        self._run_branch(cp, start, r, tag)
            self.extra_arm_branches(cps, i, tag, template_agent)

    def _base_segment_is_continue(self, cps: list[actions.Checkpoint], i: int) -> bool:
        """Is the base trajectory from cps[i] to cps[i+1] an exact continue sample?

        True when there is a next checkpoint and the base got there either in exactly
        branch_steps steps or by ending early (a submission inside the window). It
        starts from the same files and history as continue would, with the same model.
        """
        if i + 1 >= len(cps) or cps[i].submitted:
            return False
        gap = cps[i + 1].step - cps[i].step
        return gap == self.sched["branch_steps"] or (gap < self.sched["branch_steps"] and cps[i + 1].kind != "fixed")

    def _reuse_base_segment(self, cps: list[actions.Checkpoint], i: int, tag: dict) -> None:
        cp, nxt = cps[i], cps[i + 1]
        self._outcome({**tag, "action": "continue", "repeat": 0,
                       "reused_from": f"base steps {cp.step + 1}-{nxt.step}",
                       "source": cp.label, "start_commit": cp.commit, "end_commit": nxt.commit,
                       "steps_taken": nxt.step - cp.step,
                       "exit_status": nxt.base_exit_status,
                       "inner_git": nxt.visible.get("inner_git"),
                       "visible": _summary(nxt.visible), "heldout": self._heldout(nxt.commit)})

    def _run_branch(self, cp: actions.Checkpoint, start: actions.BranchStart, r: int, tag: dict,
                    steps: int | None = None) -> None:
        name = f"{cp.label}-{start.action}-r{r}"
        ws = self.store.restore(start.commit, self.out / "ws" / name)
        agent = self._agent(name, ws)
        res = agent.run_steps(start.messages, steps or self.sched["branch_steps"], first_step=start.first_step)
        end = self.store.snapshot(ws, start.commit, name, ref=f"refs/cs238/branch/{name}")
        agent.save(self.out / "trajectories" / f"{name}.json")
        self._outcome({**tag, "action": start.action, "repeat": r,
                       "source": start.source, "start_commit": start.commit, "end_commit": end,
                       "step_budget": steps or self.sched["branch_steps"], "steps_taken": res["steps_taken"], "exit_status": res["exit_status"],
                       "inner_git": self.store.inner_git_state(ws),
                       "visible": _summary(self._visible(end)), "heldout": self._heldout(end)})
        self._discard(ws)

    def run(self) -> dict:
        self._write_manifest()
        try:
            cps = self.saved_checkpoints() if self.checkpoints_from else self.base_trajectory()
            self.branches(cps)
            status = "complete"
        except BudgetExceeded as e:
            status = f"stopped: {e}"     # partial data is kept; the ledger shows exactly what ran
        finally:
            if self.spend:
                self.spend.close()
        summary = {"status": status, "ledger": self.ledger.totals()}
        if self.spend:
            summary["cumulative_spend"] = {"calls": self.spend.calls, "cost_usd": round(self.spend.cost, 6),
                                           "file": str(self.spend.path), "reminder": "commit this file"}
        (self.out / "summary.json").write_text(json.dumps(summary, indent=2))
        return summary


def _summary(v: dict) -> dict:
    return {k: v.get(k) for k in ("counts", "all_passed", "exit_code", "timed_out")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--config", type=Path, default=hconfig.DEFAULT_CONFIG)
    ap.add_argument("--variant", default="base")
    ap.add_argument("--run-id")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--visible", nargs="*", help="one pytest invocation for visible tests (default: tests.toml)")
    ap.add_argument("--repeats", type=int)
    ap.add_argument("--base-only", action="store_true", help="base trajectory and graded checkpoints only (#8 stage 1)")
    ap.add_argument("--fake-script", choices=["noop"], help="use the scripted model (no API)")
    ap.add_argument("--plan", action="store_true", help="print the call budget and exit")
    ap.add_argument("--approved-plan", action="store_true", help="required for real model calls")
    args = ap.parse_args()

    cfg = hconfig.load(args.config)
    if args.plan:
        print(json.dumps(plan(cfg, base_only=args.base_only), indent=2))
        return
    if args.fake_script:
        cfg["worker"]["model"] = FAKE_MODEL
    elif not args.approved_plan:
        sys.exit("real model calls need an approved dry-run plan: pass --approved-plan only once the team has approved it")
    task = next((t for t in bmanifest.all_tasks() if t.id == args.task), None)
    if task is None:
        sys.exit(f"unknown task {args.task}")
    run_id = args.run_id or time.strftime("%Y%m%d-%H%M%S") + f"-{task.id}"
    out = args.out or bmanifest.cache_dir() / "runs" / run_id
    script_for = (lambda branch: ["git status --short", "python -m pytest -q -p no:cacheprovider tests -x -q 2>&1 | tail -3"]) \
        if args.fake_script else None
    summary = TaskRun(task, cfg, out, run_id=run_id, variant=args.variant, visible_args=args.visible,
                      script_for=script_for, repeats=args.repeats, base_only=args.base_only).run()
    print(json.dumps(summary, indent=2))
    print(f"output: {out}")


if __name__ == "__main__":
    main()
