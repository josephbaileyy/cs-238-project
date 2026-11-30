# Step-by-step stopping experiment (plan, Nov 30)

**Why:** our data says the decision that matters for a capable agent is *when to stop*, not how to recover. Our decision points (steps 10, 20, submit) are too coarse to measure that well. This run grades the agent's files after **every** step, so we can see when each task is first solved, how much work follows, and whether simple stopping rules or a stopping POMDP can catch it.

**Where to run:** on the machine that has the SWE-bench Pro `cs238n` Docker images (about 104 GB; probably Andres's Mac or the team VM). Jo's laptop doesn't have them.

**Cost:** at most 720 Haiku calls, about $1. Roughly 4 hours wall-clock with 2 jobs. Spend is $19.97 of the $30 cap, so no cap change is needed.

## Steps

1. Pull `main`. Set up the harness venv as in `harness/README.md`.
2. Copy `harness/config/pilot.toml` to `harness/config/stopgrid.toml` and set `checkpoints = [1, 2, ..., 30]` under `[schedule]`. The `--checkpoints` flag is refused for real runs, so it has to be the config.
3. **Free dry run** (scripted model, no API calls):
   ```sh
   python -m harness.swepro batch --stage stopgrid-dry --split dev --tasks teleport-7744f72c \
     --config harness/config/stopgrid.toml --base-only --fake-script gold --jobs 1
   ```
   **Check before going on:** the output must contain a held-out grade of the files at *every* checkpoint, not just at the end. If `--base-only` skips that grading, the run is useless as configured. Instead, keep only the `stop` action in the config, since stop grades the current files with no rollout, and rerun the dry run.
4. Price it: add `--plan` to the real command below. Expect at most 30 calls per task and 720 in total.
5. Don't change the decision rule below after seeing results. It was committed on Nov 30, before the run, which pre-registers it.
6. Real run:
   ```sh
   python -m harness.swepro batch --stage stopgrid --split dev --config harness/config/stopgrid.toml \
     --base-only --max-output-tokens 32768 --jobs 2 --approved-plan
   ```
   Commit `runs/swepro-stopgrid/` and `spend/ledger.jsonl` when it finishes, as with every run.
7. Analysis, offline, as a new script `policies/stopgrid.py` with tests:
   - the first step at which each task is solved, the agent's own submit step, and the steps and dollars in between;
   - how often a solved state is later broken;
   - the oracle stop compared with accept-submit (the plain agent) and with simple observable rules: visible tests pass, the agent's last own test passed, submitted, each with or without a k-step delay;
   - a two-state stopping POMDP fitted leave-one-task-out;
   - a λ sweep.

## Decision rule (fix before looking)

- If an observable rule loses at most one task's worth of success (bootstrap lower bound ≥ −0.042) **and** captures at least 25% of the oracle stop's saving, then the headline is: "stopping is the decision that matters, and Y% of its value is observable."
- Otherwise the headline is: "being done isn't visible in the agent's signals. Its own submit is the best stop available, and a perfect verifier would be worth X% of spend."

Either outcome is reportable.

## Kill rule

If the dry run hasn't passed by Tue Dec 1, 10 a.m., or results aren't in by Wed Dec 2, 9 a.m., drop the run and report without it. The person running this shouldn't be the one rewriting the report.

## Notes to disclose

- Every checkpoint is labelled "fixed", so use the `submitted` field to find the agent's own submits.
- One-step segments reset the format-error counter. That's harmless at 32k output (the 32k batch had no such errors).
