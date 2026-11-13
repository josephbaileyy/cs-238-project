# Stage 2 plan: recovery actions on SWE-rebench issues (Nov 12)

Prepared by Claude Code for the team. The commands below have **not** been run: building and validating need the Linux workspace (bubblewrap, `/workspace`), and the run needs the team's go.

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

## Size and cost: needs one cap change

| | Estimate |
|---|---|
| New tasks surviving validation | ~35 of 44 (11 of 14 survived on Nov 10) → ~26 new dev |
| Dev tasks in stage 2 | ~6 current usable + ~26 new ≈ **32** |
| Calls per task (upper bound) | ~210: base ≤30 + step 10 (reset, restart × 3 × 10 = 60) + step 20 (continue, reset, rollback, restart × 3 × 10 = 120). Early submissions cut this. |
| Calls total | **≤ ~7,000** |
| Cost | Probe B was $0.0007 per call. Branches resume longer histories, so assume ~$0.001 → **≤ ~$7** |
| Spent so far | $0.52, 954 calls |

- **Dollars fit** under the $15 cap.
- **Calls don't.** `max_total_calls = 3500` in `harness/config/pilot.toml` leaves room for only about 12 tasks.
- **Proposal:** raise `max_total_calls` to **9,000** and keep `max_total_cost_usd = 15`.
- **This is the only change still needed before the real run.** It's left for the team to make, since caps are a team decision.
- **Fallback:** if the cap stays, run with `--tasks` on a fixed list of the first 12 valid dev tasks in `issues.toml` order.

## For the status update

- Everything run so far (stage 1, probes A and B) was **base trajectories only**, i.e. difficulty calibration.
- No recovery action (reset, rollback, restart, continue from a checkpoint) has been run yet. Stage 2 is the first real comparison.
