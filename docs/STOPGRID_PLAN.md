# Step-by-step stopping experiment (plan, Nov 30)

**Why:** our data says the decision that matters for a capable agent is *when to stop*, not how to recover. Our decision points (steps 10, 20, submit) are too coarse to measure that well. This run grades the agent's files after **every** step, so we can see when each task is first solved, how much work follows, and whether simple stopping rules or a stopping POMDP can catch it.

**Where to run:** on the machine that has the SWE-bench Pro `cs238n` Docker images (about 104 GB; probably Andres's Mac or the team VM). Jo's laptop doesn't have them.

**Cost:** at most 720 Haiku calls, about $1 (the 32k runs' base trajectories extrapolate to about $0.70). Logged spend is $59.98 after DeepSWE (Dec 1), so `stopgrid.toml` uses the $100 cumulative cap Andres approved for DeepSWE; with the old $30 cap the harness would refuse every call. The API key ran out of credit twice during DeepSWE: check the balance in the Anthropic Console before starting.

**Time:** about 3–8 hours with 2 jobs. Grading every step is about 1.5 hours of that (from the 32k runs' grading times); the rest is model calls, visible tests and container starts. Start it by Tuesday morning to meet the kill rule.

**Done (Dec 2): run by Andres (PR #50), outcome B. Results in `results/stopgrid/REPORT.md`; numbers in `docs/final_report/FACTS.md`.**

**Already done (Nov 30):** the config (`harness/config/stopgrid.toml`) and the analysis (`policies/stopgrid.py`, with tests). Don't rewrite either; just run them.

## Steps

1. Pull `main`. Set up the harness venv as in `harness/README.md`.
2. The config exists: `harness/config/stopgrid.toml` is `pilot.toml` with `checkpoints = [1, ..., 30]`. (The `--checkpoints` flag is refused for real runs, which is why it's a config.)
3. **Free dry run** (scripted model, no API calls):
   ```sh
   python -m harness.swepro batch --stage stopgrid-dry --split dev --tasks teleport-7744f72c \
     --config harness/config/stopgrid.toml --base-only --fake-script gold --jobs 1
   ```
   The scripted model applies the reference fix at step 2 and never submits. **Check before going on:**
   ```sh
   python -m policies.stopgrid --runs runs/swepro-stopgrid-dry --out /tmp/stopgrid-dry
   ```
   `/tmp/stopgrid-dry/REPORT.md` must list the task as first solved at step 2 and ending at step 30. That proves every checkpoint got a held-out grade. (The code already does this: with `--base-only` the harness still writes a graded `stop` row at every checkpoint, `harness/run.py:271-277`.) Don't commit the dry run's output.
4. Price it: add `--plan` to the real command below. It should print `"per_task_max_calls": 30` and `"max_calls": 720` (checked Nov 30).
5. Don't change the decision rule below after seeing results. It was committed on Nov 30, before the run, which pre-registers it.
6. Real run:
   ```sh
   python -m harness.swepro batch --stage stopgrid --split dev --config harness/config/stopgrid.toml \
     --base-only --max-output-tokens 32768 --jobs 2 --approved-plan
   ```
   Commit `runs/swepro-stopgrid/` and `spend/ledger.jsonl` when it finishes, as with every run.
7. Analysis, offline (seconds):
   ```sh
   python -m policies.stopgrid          # runs/swepro-stopgrid -> results/stopgrid/{REPORT.md,results.json}
   ```
   Commit `results/stopgrid/`. The report covers:
   - the first step at which each task is solved, the agent's own submit step, and the steps and dollars in between;
   - how often a solved state is later broken;
   - the oracle stop compared with the plain agent (accept its own submit) and with simple observable rules: visible tests pass, the agent's last own test passed, both, each with a delay of 0, 2 or 5 steps;
   - a two-state (done / not done) stopping POMDP fitted leave-one-task-out;
   - a λ sweep.
   It also prints which outcome of the decision rule below holds. Anything you try beyond it goes under "Exploratory" in the report.

## Decision rule (fix before looking)

- If an observable rule loses at most one task's worth of success (bootstrap lower bound ≥ −0.042) **and** captures at least 25% of the oracle stop's saving, then the headline is: "stopping is the decision that matters, and Y% of its value is observable."
- Otherwise the headline is: "being done isn't visible in the agent's signals. Its own submit is the best stop available, and a perfect verifier would be worth X% of spend."

Either outcome is reportable.

**Definitions (Nov 30, written with the analysis code, before any data):**
- *Plain agent:* the base trajectory's last step (its own submit, or step 30).
- *Oracle stop:* the first step whose files pass the held-out tests, or the plain agent's end if none do. Its *saving* is the plain agent's mean spend minus the oracle stop's.
- *Perfect verifier* (the X in outcome B): the oracle stop, but it also stops never-solved tasks after step 1. X = its saving as a share of the plain agent's spend.
- *Observable rule* (the decision): one of the 9 fixed rules above, **chosen leave-one-task-out**. On the other 23 tasks, pick the rule with the largest saving whose success is at most 0.042 below the plain agent's; apply it to the held-out task. Choosing on the same tasks it's scored on would flatter it. Whether any single fixed rule passes is reported too, but with 9 rules it isn't the decision.
- *Lower bound:* paired task bootstrap of the success difference against the plain agent, 95%, 2,000 draws, seed 238 (as in the other analyses). *Capture:* the rule's saving divided by the oracle stop's.

## Kill rule

If the dry run hasn't passed by Tue Dec 1, 10 a.m., or results aren't in by Wed Dec 2, 9 a.m., drop the run and report without it. The person running this shouldn't be the one rewriting the report.

## Notes to disclose

- Every checkpoint is labelled "fixed", so use the `submitted` field to find the agent's own submits.
- One-step segments reset the format-error counter. That's harmless at 32k output (the 32k batch had no such errors).
