# Handoff, Nov 10: pilot results and the difficulty probes

Written by Claude for the team; numbers are from the run reports linked below. Interpretation and decisions are the team's. The status update (due Nov 13) must be in our own words.

## Where things stand

| What | Result | Report |
|---|---|---|
| Stage 0 (smoke test) | All checks passed, $0.003 | `runs/stage0/REPORT.md` (branch `pilot-runs`) |
| Stage 1 (10 dev tasks × 2 prompts × 3) | 55 of 60 trajectories submitted before step 10. Under the fixed checker only `combine-from-key-to-key` ever failed. Base and lazy-plus-names barely differ. | `runs/stage1/REPORT.md` |
| Probe A: combined RefactorBench (3 combos × 3, 40-step horizon) | All 9 submitted early (steps 10–33). 2 of 9 ended unsolved, both on combo-requests-1. Only 1 reached a scheduled checkpoint. | `runs/probe-combined/REPORT.md` |
| Probe B: SWE-rebench issues (8 dev tasks × 3, 20-step horizon) | **Running at handoff** (started about 9:00 PT Nov 10, expected about 2–3 hours; grading is the slow part). Claude pushes each run and the report as they finish. | `runs/probe-issues/REPORT.md` (when done) |

Total spend so far: **$0.31, 647 calls** (`spend/ledger.jsonl`), against approved caps of $15 / 3,500 calls. Probe B should add well under $1.

Branches: `pilot-runs` (stages 0–1) → `difficulty-probe` (probes, built on top). Neither is merged into `main` yet.

## Deviations to disclose

1. **Temperature 1** instead of 0.6: Claude Haiku 5.5 accepts only temperature 1 (`harness/DRY_RUN_PLAN.md`, Deviation).
2. **One stage 1 run was redone** after the workspace's 2-hour job limit killed it mid-run. Its 2 paid calls are in the spend log.
3. **Probes changed the schedule.** The combined probe used checkpoints at 20 and 40 (`harness/pilot.py`, `PROBE_SCHEDULES`); the issue probe uses the original 10/20.
4. **Contamination.** RefactorBench has been public since 2024–25. The SWE-rebench tasks are from Feb–Mar 2026, before Haiku 5.5's June 2026 training cutoff, so they're fresher but not guaranteed unseen. (Post-June tasks exist only on Harbor's hub, which this workspace can't download from.)
5. **Andres's key** has a $100 Console limit; the plan said about $20 as a backstop. Our own $15 cap still applies.

## What changed in the code (`difficulty-probe`)

- `benchmark/combined.toml`, `build_combined.py`: combined tasks. The prompt lists every part. Solved means every part passes its own fixed checker and behavioral tests; per-part results are recorded. The references compose and pass (`combined_validation.json`). The header explains which pairings were excluded and why.
- `benchmark/issues.py`, `issues.toml`, `issues/`: SWE-rebench issue tasks.
  - **Snapshot:** the repo at the base commit, with no upstream history, so `git log` can't leak the fix.
  - **Venv:** the task's own pip install commands, run with uv from host path `/workspace`. Editable installs then resolve inside every sandboxed branch.
  - **Held-out grading:** the upstream test patch plus FAIL_TO_PASS and PASS_TO_PASS.
  - **Validation:** the original fails FAIL_TO_PASS and passes PASS_TO_PASS; the upstream fix passes everything, twice.
  - 14 tasks were selected by a fixed rule (in `issues.toml`) and 11 validated: 8 dev, 3 held-out (`issues_build.json`). Dropped: pyinfra ×2 (install fails without upstream git history) and fusesoc (its own tests fail with the fix).
- `harness/run.py`: any task kind (`manifest.spec_for`, `task_env`), with combined and issue held-out grading. `harness/pilot.py`: `probe-combined` / `probe-issues` stages (base trajectories, dev tasks, no gate).

## Next decisions (team)

1. **Read the probe B report.** Haiku is too easy a worker for RefactorBench even when tasks are combined. The question is whether issue tasks give unsolved checkpoints at step 10/20 in about 30–70% of trajectories, rather than early submissions.
   - **If yes:** stage 2 (full branching) on the 8 dev issue tasks. That needs a new cost plan and cap approval: about 220 calls per task, so about 1,800 calls, plus grading time. Run `python3 harness/estimate.py` with adjusted inputs.
   - **If no:** options are harder issue tasks (relax the size filter), a tighter step budget, or writing up "the recovery decision rarely arises for this worker on these tasks" as the main finding.
2. **Status update (Nov 13):** re-introduce the problem, what we've done (harness, checker audit, stage 0–1, probes), and the revised timeline. Our own words.
3. **POMDP formulation (#3):** still ours to write. Claude only checks it against the harness's state/observation/action definitions.

## How to run things

Setup on a fresh Linux machine (the harness needs bubblewrap):

```sh
python3 benchmark/fetch.py && python3 benchmark/setup_env.py --python python3.12
apt-get install bubblewrap
uv venv -p 3.12 ~/.cache/cs238/venvs/harness
VIRTUAL_ENV=~/.cache/cs238/venvs/harness uv pip install mini-swe-agent==2.4.6 pytest==8.3.5
python3 benchmark/issues.py build          # about 30 min; clones repos, builds per-task venvs (needs network)
~/.cache/cs238/venvs/harness/bin/python benchmark/issues.py validate
~/.cache/cs238/venvs/harness/bin/python benchmark/build_combined.py
```

Runs (key in the environment only, never committed):

```sh
export ANTHROPIC_API_KEY=...
~/.cache/cs238/venvs/harness/bin/python -m harness.pilot probe-issues --approved-plan   # resumes: finished runs are skipped
~/.cache/cs238/venvs/harness/bin/python -m harness.pilot probe-issues --fake --no-push  # free dry run
```

Each run is committed and pushed with the spend log. A run killed mid-way (no `summary.json`) is redone from scratch on the next invocation; its paid calls stay in the spend log.
