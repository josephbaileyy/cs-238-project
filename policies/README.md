# Policies (issue #7; the belief-based controller comes in #12)

AI-assisted code (Claude), reviewed by the team; disclose it in the report.

```sh
python -m policies.evaluate RUN_DIR [RUN_DIR ...] --lambdas 0 1 10 100 --json results.json
~/.cache/cs238/venvs/harness/bin/python -m pytest policies/tests -q     # ~40 s, no model calls
```

## Baselines (`baselines.py`)

| Policy | Rule |
|---|---|
| `always-continue` | never intervene; run to the step cap |
| `stop-on-submit-and-visible-pass` | **primary stop baseline:** stop when the agent has submitted and the visible tests pass, else continue |
| `reference:stop-on-visible-pass-naive` | reference only: stop as soon as the visible tests pass (the untouched repo already passes them) |
| `restart-after-{k}-failures` | restart once visible tests have failed at k consecutive checkpoints (k = 1, 2) |
| `fixed-{reset_context, rollback, restart, stop}` | that action at the first decision point (README: "each single fixed action") |
| `reset-at-last` | continue, then reset context at the last decision point (the optional scheduled reset) |

A policy sees an `Observation`: step, steps left, whether this is the last decision point, decision kind (fixed / early_submit / early_exit), whether the agent submitted, visible-test pass/fail and failure count, tokens spent so far, and the visible results at earlier checkpoints. It never sees held-out results, and a test checks that no such field exists.

## Offline evaluation (`evaluate.py`)

Policies are scored on the outcome tables the harness collects, without new model calls:

- **Continue at an earlier decision point follows the base trajectory to the next one.** The runner records that segment as continue repeat 0, so this needs no extra data.
- **Any other action ends the episode** with that action's branches, as does continue at the last decision point. The outcome is the **mean over the action's repeats**.
- **Cost** = the base trajectory's spend up to the decision point + the mean branch spend, from the ledger. Rollback at the first decision point uses restart's samples, which are the same state (team decision).
- **Metrics are averaged per task first, then over tasks:**
  - held-out success under the **fixed** and the **original** checker
  - **false acceptance** (visible pass, held-out fail at the end)
  - raw tokens and price-weighted cost
  - reward = success − λ·cost, swept over λ, with the best policy per λ (`frontier`)

**Caveat for the analysis.** On refactoring tasks the repo's own tests usually pass on the untouched code, so the naive `reference:stop-on-visible-pass-naive` can stop on unfinished work at the first checkpoint. The fake-model test shows this: it stops at once, with false acceptance 1.0. That's what the false-acceptance metric is for, and why the primary stop baseline also requires the agent to have submitted (team decision, Nov 3). It also means "visible pass" alone is a weak signal of being done, which matters for the observation model in #11.
