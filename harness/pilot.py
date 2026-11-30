"""Stage driver for the #8 real-task pilot (harness/DRY_RUN_PLAN.md). AI-assisted (Claude).

    python -m harness.pilot stage0 --approved-plan
    python -m harness.pilot stage1 --approved-plan
    python -m harness.pilot stage2 --approved-plan --variant {base|lazy_names}
    python -m harness.pilot stage2-issues --approved-plan      # stage 2 on SWE-rebench issues (Nov 12)
    python -m harness.pilot stage2-restart-full --approved-plan  # restart_full on stage2-issues runs made before it (Nov 18)
    python -m harness.pilot stageN --fake ...         # scripted model: no API, no spend (tests, dry runs)
    python -m harness.pilot probe-combined --approved-plan   # Nov 10 difficulty probes (base trajectories
    python -m harness.pilot probe-issues --approved-plan     # only, dev tasks, 3 each; no gate)

Gates (team decision, Nov 3) are enforced here, not just by convention:
- Each stage runs its jobs, writes runs/<stage>/REPORT.md, and STOPS. Nothing chains.
- stage1 refuses to start unless runs/stage0/REPORT.md exists; stage2 unless
  runs/stage1/REPORT.md exists AND --variant names the variant the team chose.
- Real runs also need ANTHROPIC_API_KEY, non-zero caps in the config (set only once the
  key arrives), and --approved-plan.
- A run that stops early (a cap was reached, or anything else) stops the driver; it is
  never retried automatically. Completed runs are skipped when a stage is re-invoked.

After every run the durable part of its output is copied into the repo (runs/<stage>/<run_id>/),
committed together with spend/ledger.jsonl, and pushed, because this cloud workspace can be
reclaimed. Kept: manifest, summary, outcomes, ledger, checkpoints and trajectories (gzipped), and
the checkpoint store as a git bundle.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import config as hconfig
from .models import FAKE_MODEL
from .run import REPO_ROOT, TaskRun, bmanifest

STAGES = ("stage0", "stage1", "stage2", "probe-combined", "probe-issues", "stage2-issues", "stage2-restart-full",
          "heldout-issues")
# Difficulty probes (Nov 10): combined RefactorBench tasks get a longer horizon, since each
# part took about 8 steps in stage 1. Issue tasks keep the original schedule.
PROBE_SCHEDULES = {"probe-combined": {"checkpoints": [20, 40], "branch_steps": 20}, "probe-issues": {}}
VARIANTS = ("base", "lazy_names")                  # #8: base vs lazy-plus-required-names
STAGE0_RUN_CAPS = {"max_calls": 21, "max_cost_usd": 0.25}   # approved: stage 0 per-run caps
TRAILER = ("\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"
           "Claude-Session: https://claude.ai/code/session_01Cne8RbYhSd8PcsgK6tjs2W")


def dev_tasks() -> list:
    split = json.loads((bmanifest.BENCH_DIR / "split.json").read_text())
    tasks = {t.id: t for t in bmanifest.load()["task_objs"]}
    return [tasks[t] for t in split["dev"]]


def jobs(stage: str, *, variant: str | None, repeats: int, task_ids: list[str] | None,
         runs_dir: Path = REPO_ROOT / "runs") -> list[dict]:
    """The pre-declared job list for a stage (DRY_RUN_PLAN.md). Not chosen by outcomes."""
    tasks = [t for t in dev_tasks() if not task_ids or t.id in task_ids]
    if stage == "stage0":
        t = tasks[0]
        return [dict(run_id=f"stage0-{t.id}-smoke1", task=t, variant="base", base_only=True, checkpoints=[1]),
                dict(run_id=f"stage0-{t.id}-base", task=t, variant="base", base_only=True, checkpoints=None)]
    if stage == "stage1":
        return [dict(run_id=f"stage1-{t.id}-{v}-r{r}", task=t, variant=v, base_only=True, checkpoints=None)
                for t in tasks for v in VARIANTS for r in range(repeats)]
    if stage == "probe-combined":
        return [dict(run_id=f"{stage}-{t.id}-r{r}", task=t, variant="base", base_only=True, checkpoints=None)
                for t in bmanifest.load_combined() if t.split == "dev" and (not task_ids or t.id in task_ids)
                for r in range(repeats)]
    if stage == "probe-issues":
        import issues  # noqa: PLC0415
        return [dict(run_id=f"{stage}-{t.id}-r{r}", task=t, variant="base", base_only=True, checkpoints=None)
                for t in issues.load_tasks() if t.split == "dev" and (not task_ids or t.id in task_ids)
                for r in range(repeats)]
    if stage == "stage2":
        return [dict(run_id=f"stage2-{t.id}-{variant}", task=t, variant=variant, base_only=False, checkpoints=None)
                for t in tasks]
    if stage == "stage2-issues":
        # Team vote, Nov 12: stage 2 runs on the SWE-rebench issue tasks (benchmark/issues.toml):
        # dev split, valid, not excluded. One base trajectory per task with full branching from
        # every decision point; the default schedule (30-step cap, checkpoints 10/20, 10-step
        # branches, 3 repeats per action), as in probe-issues.
        import issues  # noqa: PLC0415
        return [dict(run_id=f"{stage}-{t.id}", task=t, variant="base", base_only=False, checkpoints=None)
                for t in issues.load_tasks() if t.split == "dev" and (not task_ids or t.id in task_ids)]
    if stage == "heldout-issues":
        # Team, Nov 24: the 9 held-out issue tasks, run ONCE after the policy was fixed on the
        # dev tasks (results/nov25). Same schedule as stage2-issues, restart_full included.
        import issues  # noqa: PLC0415
        return [dict(run_id=f"{stage}-{t.id}", task=t, variant="base", base_only=False, checkpoints=None)
                for t in issues.load_tasks() if t.split == "heldout" and (not task_ids or t.id in task_ids)]
    if stage == "stage2-restart-full":
        # Team, Nov 18: add restart_full to the stage2-issues runs made before the arm existed,
        # from their saved decision points (no new base trajectories). Later stage2-issues runs
        # include it themselves ([schedule] extra_arms).
        import issues  # noqa: PLC0415
        out = []
        for t in issues.load_tasks():
            src = runs_dir / "stage2-issues" / f"stage2-issues-{t.id}"
            if t.split != "dev" or (task_ids and t.id not in task_ids) or not (src / "summary.json").exists():
                continue
            if json.loads((src / "summary.json").read_text())["status"] != "complete":
                continue
            if "restart_full" in (json.loads((src / "manifest.json").read_text()).get("extra_arms") or []):
                continue
            out.append(dict(run_id=f"{stage}-{t.id}", task=t, variant="base", base_only=False,
                            checkpoints=None, checkpoints_from=src))
        return out
    raise ValueError(stage)


def check_gate(stage: str, runs_dir: Path, variant: str | None) -> None:
    if stage == "stage1" and not (runs_dir / "stage0" / "REPORT.md").exists():
        sys.exit("gate: stage1 needs runs/stage0/REPORT.md (run stage0, report, and wait for the team)")
    if stage == "stage2":
        if not (runs_dir / "stage1" / "REPORT.md").exists():
            sys.exit("gate: stage2 needs runs/stage1/REPORT.md")
        if variant not in VARIANTS:
            sys.exit(f"gate: stage2 needs --variant {VARIANTS} as chosen by the team after stage 1")
    if stage == "stage2-issues" and not (runs_dir / "probe-issues" / "REPORT.md").exists():
        sys.exit("gate: stage2-issues needs runs/probe-issues/REPORT.md")
    if stage == "stage2-restart-full" and not (runs_dir / "stage2-issues" / "REPORT.md").exists():
        sys.exit("gate: stage2-restart-full needs runs/stage2-issues/REPORT.md")
    if stage == "heldout-issues" and not (REPO_ROOT / "results" / "nov25" / "REPORT.md").exists():
        sys.exit("gate: heldout-issues needs results/nov25/REPORT.md (the policy fixed on the dev tasks)")


def check_real_run_allowed(cfg: dict, approved: bool) -> None:
    w, b = cfg["worker"], cfg["budget"]
    problems = []
    if not approved:
        problems.append("--approved-plan not given")
    if not os.environ.get(w["api_key_env"]):
        problems.append(f"{w['api_key_env']} is not set")
    if not (b["max_calls"] and b["max_cost_usd"] and b["max_total_calls"] and b["max_total_cost_usd"]):
        problems.append("caps in harness/config/pilot.toml are still 0 (set them when the key arrives)")
    if w["model"] not in cfg["prices"]:
        problems.append(f"no price entry for {w['model']}")
    if problems:
        sys.exit("real run refused: " + "; ".join(problems))


def check_run_caps(cfg: dict, job_list: list[dict]) -> None:
    """Refuse to start when a job's worst case exceeds the per-run call cap: it would stop
    partway (and halt the driver) instead of finishing. Raise [budget] max_calls first."""
    from .run import extra_arm_max_calls, plan  # noqa: PLC0415
    s, cap = cfg["schedule"], cfg["budget"]["max_calls"]
    for job in job_list:
        need = extra_arm_max_calls(s) if job.get("checkpoints_from") else \
            plan(cfg, base_only=job["base_only"])["per_task_max_calls"]
        if need > cap:
            sys.exit(f"real run refused: {job['run_id']} may need {need} calls, above the per-run cap "
                     f"max_calls = {cap} in harness/config/pilot.toml (raise it with the team's approval)")


def persist(src: Path, dest: Path) -> None:
    """Copy the durable part of a run into the repo (small files plain, big ones gzipped)."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for name in ("manifest.json", "summary.json", "outcomes.jsonl", "ledger.jsonl"):
        if (src / name).exists():
            shutil.copyfile(src / name, dest / name)
    for sub in ("checkpoints", "trajectories"):
        if (src / sub).exists():
            (dest / sub).mkdir()
            for f in sorted((src / sub).glob("*.json")):
                with open(f, "rb") as fin, gzip.open(dest / sub / (f.name + ".gz"), "wb", compresslevel=9) as fout:
                    shutil.copyfileobj(fin, fout)
    if (src / "store.git").exists():
        subprocess.run(["git", "bundle", "create", "-q", str(dest / "store.bundle"), "--all"],
                       cwd=src / "store.git", check=True, capture_output=True)


def git_commit_and_push(paths: list[Path], message: str, push: bool) -> None:
    branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=REPO_ROOT,
                            capture_output=True, text=True, check=True).stdout.strip()
    if branch in ("main", "master"):
        sys.exit("refusing to commit run data on main: check out a pilot branch first")
    subprocess.run(["git", "add", "--", *map(str, paths)], cwd=REPO_ROOT, check=True)
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=REPO_ROOT).returncode == 0:
        return
    subprocess.run(["git", "commit", "-q", "-m", message + TRAILER], cwd=REPO_ROOT, check=True)
    if push:
        subprocess.run(["git", "push", "-q", "-u", "origin", branch], cwd=REPO_ROOT, check=True)


def fake_script(branch: str) -> list[str]:
    return ["git status --short", "ls src", "python -m pytest -q -p no:cacheprovider -x tests 2>&1 | tail -2"]


def run_stage(stage: str, *, cfg: dict, runs_dir: Path, variant: str | None, repeats: int,
              task_ids: list[str] | None, fake: bool, commit: bool, push: bool, cache_root: Path) -> dict:
    stage_dir = runs_dir / stage
    stage_dir.mkdir(parents=True, exist_ok=True)
    spend_file = REPO_ROOT / cfg["budget"]["cumulative_ledger"]
    done, stopped = [], None
    job_list = jobs(stage, variant=variant, repeats=repeats, task_ids=task_ids, runs_dir=runs_dir)
    if not fake and stage not in PROBE_SCHEDULES and stage != "stage0":   # probes/stage 0 change the schedule
        check_run_caps(cfg, job_list)
    for job in job_list:
        dest = stage_dir / job["run_id"]
        if (dest / "summary.json").exists():
            prev = json.loads((dest / "summary.json").read_text())
            if prev["status"] == "complete":
                done.append(job["run_id"])
                continue
            sys.exit(f"{job['run_id']} exists but did not complete ({prev['status']}); "
                     "not retrying automatically. Decide with the team, then remove that run directory.")
        run_cfg = json.loads(json.dumps({k: v for k, v in cfg.items() if not k.startswith("_")}))
        run_cfg["_path"] = cfg["_path"]
        if job["checkpoints"]:
            run_cfg["schedule"]["checkpoints"] = job["checkpoints"]
        run_cfg["schedule"].update(PROBE_SCHEDULES.get(stage, {}))
        if stage == "stage0":
            for k, v in STAGE0_RUN_CAPS.items():
                run_cfg["budget"][k] = min(run_cfg["budget"][k], v) if run_cfg["budget"][k] else v
        if fake:
            run_cfg["worker"]["model"] = FAKE_MODEL
        out = cache_root / stage / job["run_id"]
        if out.exists():
            shutil.rmtree(out)
        print(f"[{stage}] {job['run_id']} ...", flush=True)
        t0 = time.monotonic()
        summary = TaskRun(job["task"], run_cfg, out, run_id=job["run_id"], variant=job["variant"],
                          script_for=fake_script if fake else None, base_only=job["base_only"],
                          checkpoints_from=job.get("checkpoints_from")).run()
        summary["wall_seconds"] = round(time.monotonic() - t0, 1)
        (out / "summary.json").write_text(json.dumps(summary, indent=2))
        persist(out, dest)
        if commit:
            paths = [dest] + ([spend_file] if spend_file.exists() else [])
            git_commit_and_push(paths, f"pilot: {stage} {job['run_id']} ({summary['status']}) (#8)", push)
        print(f"[{stage}] {job['run_id']}: {summary['status']}, {summary['ledger']['calls']} calls, "
              f"${summary['ledger']['cost_usd']:.4f}", flush=True)
        if summary["status"] != "complete":
            stopped = job["run_id"]
            break
        done.append(job["run_id"])
    from . import pilot_report
    report = pilot_report.write(stage_dir, cfg)
    reports = [stage_dir / "REPORT.md", stage_dir / "report.json"]
    if stage in ("stage2-issues", "stage2-restart-full"):   # the two share one merged stage 2 table
        other = runs_dir / ("stage2-restart-full" if stage == "stage2-issues" else "stage2-issues")
        if (other / "REPORT.md").exists():
            pilot_report.write(other, cfg)
            reports += [other / "REPORT.md", other / "report.json"]
    if commit:
        git_commit_and_push(reports, f"pilot: {stage} report (#8)", push)
    return {"stage": stage, "completed_runs": done, "stopped_at": stopped, "report": str(stage_dir / "REPORT.md"),
            "summary": report["spend"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=STAGES)
    ap.add_argument("--variant", choices=VARIANTS, help="stage 2 only: the variant the team chose")
    ap.add_argument("--approved-plan", action="store_true")
    ap.add_argument("--fake", action="store_true", help="scripted model: no API calls, no spend")
    ap.add_argument("--config", type=Path, default=hconfig.DEFAULT_CONFIG)
    ap.add_argument("--runs-dir", type=Path, default=REPO_ROOT / "runs")
    ap.add_argument("--repeats", type=int, default=3, help="stage 1 base trajectories per task and variant")
    ap.add_argument("--tasks", help="comma-separated subset of dev tasks (testing only)")
    ap.add_argument("--no-commit", action="store_true")
    ap.add_argument("--no-push", action="store_true")
    args = ap.parse_args()

    cfg = hconfig.load(args.config)
    if not args.fake:
        check_real_run_allowed(cfg, args.approved_plan)
    check_gate(args.stage, args.runs_dir, args.variant)
    result = run_stage(args.stage, cfg=cfg, runs_dir=args.runs_dir, variant=args.variant, repeats=args.repeats,
                       task_ids=args.tasks.split(",") if args.tasks else None, fake=args.fake,
                       commit=not args.no_commit, push=not args.no_push,
                       cache_root=bmanifest.cache_dir() / "pilot-runs")
    print(json.dumps(result, indent=2))
    print(f"\nGATE: {args.stage} finished. Read {result['report']} and wait for the team before the next stage.")


if __name__ == "__main__":
    main()
