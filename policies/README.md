# Policies (baselines #7; fitted POMDP controller #11, #12)

AI-assisted code (Claude), reviewed by the team; disclose it in the report.

```sh
python -m policies.evaluate RUN_DIR [RUN_DIR ...] --lambdas 0 1 10 100 --json results.json
python -m policies.report_nov25        # fit + leave-one-task-out comparison + figures -> results/nov25/
python -m policies.headroom            # in-sample vs cross-fit oracle, task/decision-point split, failure causes -> results/headroom/
python -m policies.cost_frontier       # success-vs-$ frontier, termination lag, cross-fitted stop rule -> results/cost_frontier/
python -m policies.structure           # actions at equal step budget, harm from a solved state, 4k vs 32k, rescue rate -> results/structure/
python -m policies.false_acceptance    # reward - c*false acceptance + a flag action (pre-registered: docs/FALSE_ACCEPTANCE_PLAN.md) -> results/false_acceptance/
python -m policies.voi                 # bound on any policy, value of perfect state info vs. observable signals, detectability -> results/voi/
python -m policies.deepswe             # the analyses above on DeepSWE (60/20 schedule) -> results/deepswe/analysis/
python -m policies.stopgrid            # step-by-step stopping, once runs/swepro-stopgrid exists (pre-registered: docs/STOPGRID_PLAN.md) -> results/stopgrid/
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
| `accept-submit` | the plain agent (Nov 30): stop at the agent's own submit (an early submit, or a submit on step 10/20) and at an `early_exit` (the plain run also ends there and its files are graded); continue at step 10/20 otherwise. `always-continue` instead rejects the submit (the harness nudges the agent to keep working). Listed last so ties for "best baseline" still go to the earlier ones. |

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

## Belief-based controller (`pomdp.py`, `report_nov25.py`)

- **Model** (as in the status update):
  - hidden h = (d, q), with 8 values;
  - observation o = (submitted, visible pass);
  - one recovery choice per episode.
- **Labels** (team choice (a)):
  - q at a training decision point is S if stopping passes. Otherwise it is the status whose action does best: C = continue, R = reset_context, X = rollback/restart/restart_full. Ties go to the least intervention, and a point where nothing works is X.
  - d is hard if any point in the task is not S.
- **Fitting:** the prior, O(o | h), T(h' | h, continue), P(success | h, a) and the branch costs are all estimated by counting. Sparse cells are shrunk toward the estimate pooled over d.
- **Solving:**
  - Exact backward induction over the belief. It is two levels deep, because every decision point after cp10 is the last one.
  - QMDP as the comparison.
  - The last decision point is detected from the step and whether the agent submitted, never from the evaluator's lookahead `is_last`.
- **Evaluation:** leave-one-task-out through `evaluate.rollout`, with the same per-task averaging as the baselines.
- **Report outputs:**
  - 95% bootstrap intervals over tasks;
  - a paired interval against the best baseline at each λ;
  - an observation ablation (`ABLATIONS`, including `visible3`, which separates "visible tests fail" from "no visible test passed");
  - an oracle upper bound that uses held-out results;
  - three figures, made only if matplotlib is installed.
