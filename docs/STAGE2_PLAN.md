# Stage 2 plan: recovery actions on SWE-rebench issues (Nov 12)

Prepared by Claude Code for the team. Build, validation and a fake dry run were done Nov 12 in a Linux VM (results below). The real run needs the team's go on the call cap.

## Team decisions (vote, Nov 12)

| # | Question | Decision |
|---|---|---|
| 1 | Switch from RefactorBench to SWE-rebench issues? | **Yes.** RefactorBench is saturated for Haiku, even with combined tasks. |
| 2 | Drop pyjanitor-1593 and wtforms-892? | **Yes.** Their hidden tests are stricter than the issue (`docs/HANDCHECK_NOV10.md`). Say in the report that tasks were dropped for bad tests. |
| 3 | How many tasks to add? | **On the order of tens.** |
| 4 | Approve the stage 2 run? | **Yes.** The size changes with 3, so see the call cap below. |

## What changed on this branch (`stage2-issues`)

- **`benchmark/issues.toml`**
  - pyjanitor and wtforms get `exclude = "<reason>"`. They stay recorded but never run.
  - **44 new tasks** (33 dev, 11 held-out), chosen by the same rule applied mechanically to all 167 tasks in the 2026_02 and 2026_03 splits.
  - "Light dependencies" is now a fixed filter: no compiled builds, ML frameworks or network installers.
  - pyinfra is skipped (its install already failed here), and one duplicate PR is skipped.
  - The split is set by a hash of the task id, fixed before any model run.
- **`benchmark/select_issues.py`**: the rule as a script. Its output matches the 44 additions exactly.
- **`benchmark/issues/`**: the extracted data for the new tasks (issue text, fix, test patch). The 14 original task files are unchanged.
- **`benchmark/issues.py`**: `load_tasks()` skips excluded tasks.
- **`harness/pilot.py`**: a new stage `stage2-issues`.
  - It runs the valid, not-excluded dev issue tasks with full branching: one base trajectory per task, and every recovery action × 3 repeats from every decision point.
  - It uses the default schedule (30-step cap, checkpoints at 10 and 20, 10-step branches).
  - Its gate requires `runs/probe-issues/REPORT.md`.
- **`harness/pilot_report.py`**: treats `stage2-issues` like `stage2`.
- **Tests:** a gate test, plus a test that excluded and unvalidated tasks never run.
  - On macOS the pilot and policy suites give 20 passed and 2 failed.
  - Both failures also happen before these changes: one needs bubblewrap, and the other fails because an API key is set in the shell.

## Run order (Linux workspace)

```sh
git fetch && git switch stage2-issues
python3 benchmark/issues.py build                                    # new tasks only need building; ~1-2 h for 44
~/.cache/cs238/venvs/harness/bin/python benchmark/issues.py validate # writes benchmark/issues_build.json
# commit issues_build.json, then tell the team how many tasks validated
~/.cache/cs238/venvs/harness/bin/python -m harness.pilot stage2-issues --fake --no-commit --no-push --tasks pallets__click-3239  # dry run, no spend
~/.cache/cs238/venvs/harness/bin/python -m harness.pilot stage2-issues --approved-plan
```

- **Resuming:** completed runs are skipped if the job is restarted, so the 2-hour workspace limit is fine. Re-invoke after a kill.
- **Failures:** a run that stops early halts the driver and is never retried automatically (same rules as before).

## Build and validation results (Nov 12, Lima Ubuntu 24.04 arm64 VM on Mohammed's Mac)

- **Built:** 53 of 58 tasks installed.
  - The failures are pyinfra-1630 and pyinfra-1679, which also failed for Jo, plus 3 new tasks: opensandbox-426, hats-648 and pdm-3759.
  - The snapshots of the original 14 tasks have the **same file trees** as Jo's.
  - Only the commit ids differ, because Jo's git signs commits. Each run uses the snapshot of the machine it runs on, so this doesn't matter.
- **Validated:** 35 valid in total. The original tasks match Jo's results exactly, with fusesoc invalid on both. 24 of the 44 new tasks are valid.
  - The 20 new tasks that failed: 8 have PASS_TO_PASS failing on the original code, 8 have tests that don't run in the sandbox (0 collected, usually network or missing extras), 3 failed to install, and 1 has an upstream fix that fails.
  - As the rule says, they are dropped, not fixed by hand.
- **Usable** (valid, not excluded): **33 tasks, 24 dev and 9 held-out**. The dev tasks are 6 original plus 18 new.
- **Dry run:** `stage2-issues --fake` on click-3239 and moto-9727 completed. Each recorded stop plus continue, reset_context, rollback and restart × 3 at its decision point. It cost $0 and wrote nothing to the repo or the spend ledger.

## Size and cost: needs one cap change

| | Estimate |
|---|---|
| Dev tasks in stage 2 | **24** |
| Calls per task (upper bound) | ~210: base ≤30 + step 10 (reset, restart × 3 × 10 = 60) + step 20 (continue, reset, rollback, restart × 3 × 10 = 120). Early submissions cut this. |
| Calls total | **≤ ~5,000** |
| Cost | Probe B was $0.0007 per call. Branches resume longer histories, so assume ~$0.001 → **≤ ~$5** |
| Spent so far | $0.52, 954 calls |

- **Dollars fit** under the $15 cap.
- **Calls don't.** `max_total_calls = 3500` leaves room for only about 12 tasks.
- **Proposal:** raise `max_total_calls` to **7,000** and keep `max_total_cost_usd = 15`. This is the only change still needed before the real run, and it's left for the team.

## Running it on the Mac VM instead of the cloud workspace

- `cs238-vm.yaml` (in this folder) defines the VM:
  - `limactl start --name cs238 docs/cs238-vm.yaml`, then `limactl shell cs238`;
  - the repo is mounted at `~/cs-238-project`.
- The VM has no GitHub credentials, so run with `--no-push` and push from the Mac.
- Before the first real run, set a git identity in the VM: the driver commits after every run.

## For the status update

- Everything run so far (stage 1, probes A and B) was **base trajectories only**, i.e. difficulty calibration.
- No recovery action (reset, rollback, restart, continue from a checkpoint) has been run yet. Stage 2 is the first real comparison.

## Restart with the remaining step budget (Nov 18, branch `restart-full-budget`)

Team decision (Jo, PR #28): keep the 10-step restart as the main, cost-matched comparison, and add a separate arm.

- **`restart_full`**: original files and a fresh history, like restart, but it gets the rest of the 30-step cap (`step_cap − decision step`) instead of 10 steps.
  - At step 10 that is 20 steps. At an early submission at step 6, it is 24 steps.
  - At step 20 only 10 steps are left, so it is exactly restart, and the runner reuses restart's samples.
- It is an extra arm, not a sixth action. It is on through `[schedule] extra_arms = ["restart_full"]` in `harness/config/pilot.toml`.
- **New stage2-issues runs** (the remaining 14 dev tasks) include it automatically.
- **The first 10 runs** get it from a new stage, `stage2-restart-full`.
  - It reads each finished run's saved decision points and runs only `restart_full` there.
  - It makes no new base trajectories and doesn't touch the committed runs.
  - Its outcomes go to `runs/stage2-restart-full/` and are merged into the stage 2 report and the evaluator (`python -m policies.evaluate ... --supplements runs/stage2-restart-full`).
- Baselines get `fixed-restart_full` once every episode has the arm.

**Worst case calls** (each branch uses its whole budget):

| | Calls |
|---|---|
| Remaining 14 dev tasks (full stage2-issues with the arm, ≤ 337 each) | ≤ 4,718 |
| `restart_full` on the first 10 runs (from their actual decision points) | ≤ 936 |
| Already spent | 2,364 |
| **Total** | **≤ ~8,000** |

That fits under the proposed 10,000-call cap, at about $0.0005 per call, so roughly $3–4.

**Caps (approved by Andres, Nov 19, now set):**
- Raise `max_total_calls` (proposed 10,000) and `max_total_cost_usd` (proposed $30).
- Raise the per-run `max_calls` from 230 to **at least 340**. A full run can now need 337 calls.
  - The driver now refuses to start a stage whose worst case exceeds the per-run cap, instead of stopping partway.

**Run order (in the VM):**
```sh
python -m harness.pilot stage2-issues --approved-plan --no-push        # remaining 14 dev tasks, arm included
python -m harness.pilot stage2-restart-full --approved-plan --no-push  # restart_full on the first 10
```

**Checks done on Nov 18:**
- 49 of 49 harness and policy tests pass in the VM.
- Fixed a stale test: the early-submit nudge is a tool result since the Nov 12 resume fix.
- Fixed the zero-cap tests: they now zero the caps themselves.
- A fake dry run of `stage2-restart-full` on sqlfluff worked: a 20-step budget at step 10, reuse at step 20, and `fixed-restart_full` in the merged report. It cost $0 and wrote nothing to the repo.
