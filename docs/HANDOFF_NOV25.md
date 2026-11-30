# Handoff, Nov 24: fitted T and O, POMDP vs. baselines (the Nov 25 deliverable)

Prepared by Claude Code for the team (Mohammed's session). There were no model calls; everything is computed offline from the stage 2 data on all 24 dev tasks. Numbers are in `results/nov25/REPORT.md`, with figures alongside.

```sh
python -m policies.report_nov25            # ~7 s; figures need matplotlib
```

## What was built

- **`policies/pomdp.py`:** the fitted POMDP controller from the status update.
  - Hidden state h = (d, q), 8 values. Observation o = (submitted, visible pass).
  - The action set includes restart_full.
  - Solved two ways:
    - exact backward induction over the belief (two levels, because after cp10 every decision point is the last one);
    - QMDP.
  - Leave-one-task-out: each task is played by a model fitted on the other 23.
  - Also an oracle that sees the held-out results, as an upper bound.
- **`policies/report_nov25.py`:** writes the report and figures:
  - the fitted tables;
  - the per-task visible-test check;
  - the comparison at λ = 0, 1, 3, 10, 30, 100, with bootstrap intervals over tasks;
  - the observation ablation.
- **Figures:**
  - `fig_frontier.png`: success vs. cost, with the baselines as points and the POMDP traced over λ;
  - `fig_actions.png`: success by decision point and action;
  - `fig_visible.png`: visible vs. held-out results per task.
- **Tests:** 10 new tests in `policies/tests/test_pomdp.py`. 59/59 pass in the VM.
  - One harness test still assumed only 10 stage 2 runs existed; it now expects the 10 that ran before the arm existed.

## Findings

1. **The fitted POMDP does not beat the best simple baseline at any λ.** It ties or trails, and every interval contains 0 except QMDP at λ = 30, which is worse.
   - λ = 0: reward 0.778, vs. 0.792 for always-continue.
   - λ = 10: 0.660 (QMDP 0.670), vs. 0.683 for stop-on-submit-and-visible-pass.
   - λ = 100: 0.112, identical to fixed-stop (it learns to stop at the first point).
   - Its points sit on or just under the baseline frontier in `fig_frontier.png`.
2. **The reason is the data, not the solver.** Exact and QMDP agree almost everywhere.
   - **Labels:** of the 42 labeled decision points, 30 are S, 10 are X, and only 1 each is C (sqlfluff cp10) or R (moto-9841 cp10).
   - **Stuck tasks:** 4 of the 7 stuck tasks are hopeless, with every action at every point failing (pygraphistry-1277, hermes-webui-2056, click-3239, fromager-1124).
   - **No pattern to learn:** with one C and one R, leave-one-task-out has nothing to learn "reset helps here" from. When the task is held out, that example is gone.
3. **There is little headroom even with hindsight.** At λ = 0 the oracle reaches 0.819, vs. 0.792 for always-continue, which is one task's worth of difference. Most of the oracle's gain at higher λ comes from stopping early on the 15 tasks already solved at cp10, not from choosing a recovery.
4. **The visible-test inversion (64% vs. 71%) is explained by 3 tasks where the visible tests don't work.**
   - The three tasks:
     - mtplx-21: 0 tests pass and 0 fail;
     - advanced-alchemy-673: a collection error;
     - moto-9841: the same single failure at every point.
   - Those three hold most of the "visible fail" end states, and their held-out tests mostly pass.
   - Inside the 8 tasks with both outcomes, a visible pass means 51% held-out success and a visible fail 24%.
   - The 3-valued observation `visible3` (pass / fail / nothing passed) gives the best ablation result at λ = 10 (0.700) but doesn't help elsewhere.
   - We kept the status update's observation as the main model, and report `visible3` as an ablation rather than picking it after seeing results.
5. **Observations barely matter.** At λ ≤ 3, every ablation row (including no observations at all) is within about 0.04. They differ only at λ = 10–30, by about 0.05. With 24 tasks, that is noise-level.
6. **Restart:** the extra steps help restart (0.35 to 0.59 at cp10), but it never wins. Fixed-restart_full is the most expensive baseline.

**Suggested framing for the report:** a valid negative result (issue #12: "if a simple rule matches it, that's a valid result"). On this benchmark Haiku either solves a task by itself or fails it whatever we do, so a recovery controller has almost nothing to gain over "continue, and stop on submit + visible pass". The data says this more than the method does.

## Held-out evaluation (run Nov 24, once)

Results are in `results/heldout/REPORT.md` (`python -m policies.heldout_eval`). The run data is in `runs/heldout-issues/`.

- **The run:** 9 tasks, 2,141 calls, $1.57.
- **Team ledger now:** 7,889 calls / $5.05 of the 10,000 / $30 caps.
- **The policy:** fitted once on the 24 dev tasks and not changed after seeing held-out data.
- **One rerun:** schemathesis-3933 crashed partway through a harness bug, not a result.
  - Cause: a `git diff` with a non-UTF-8 byte while building the rollback prompt.
  - Fix: `harness/store.py` now decodes with `errors="replace"`, with a regression test.
  - Only that task was rerun from scratch; its crashed attempt (about 164 calls) is in the ledger. No other task was rerun.

**Findings**

1. **The held-out tasks are much harder than dev.**
   - Every simple baseline solves 1 of 9 (11%), against about 79% on dev.
   - The one task always solved is django-environ-592; the other 8 are stuck at cp10.
   - So the POMDP, fitted on mostly easy tasks, is being tested on a different distribution.
2. **restart_full is the only thing that helps.**
   - Fixed-restart_full reaches 0.259 [0.04, 0.56]: it solves schemathesis-3933 on all 3 repeats and sqlglot-7187 on 1 of 3.
   - It is the best policy at λ ≤ 10. At λ = 0 it equals the oracle.
   - On dev it never won. This is the clearest held-out difference.
3. **The POMDP matches the middle of the baselines, not the best.**
   - λ ≤ 3: 0.111. The paired difference vs. restart_full is [−0.37, 0], so it trails.
   - λ = 10: 0.011, close to stop-on-submit-and-visible-pass.
   - λ = 30: worse than the best baseline. Exact picks reset at cp10 on 8 tasks and scores −0.291, against −0.072 for fixed-stop. QMDP scores −0.188.
   - λ = 100: it stops at once, tying fixed-stop.
   - Why: it rarely chooses restart_full, because on dev restart_full was expensive and seldom the best action.
4. **False acceptance is high.** 0.63–0.89: Haiku submits wrong fixes on most held-out tasks. The visible tests don't catch this.

**For the report:** the dev result (nothing to gain over simple rules) does not transfer cleanly. On harder tasks, a long restart helps and our fitted model does not see it. That is distribution shift between dev (mostly solved) and held-out (mostly stuck), with only 9 tasks: the intervals are wide.

## What's left (Dec 4 report)

- ~~Held-out evaluation, once~~: **done Nov 24**; see the section above.
- **More stuck tasks would help more than anything else.** Options:
  - loosen the selection rule;
  - add a newer SWE-rebench month;
  - give a harder step budget (fewer steps) so more tasks get stuck. This is a design change.
- **Sensitivity checks**, offline and cheap:
  - shrinkage strength (`alpha`, `beta` in `fit`);
  - the tie-break in the q labels;
  - labeling hopeless points separately from X.
- **Does rollback help at all?** (added Nov 27) Offline, no new calls. From the same decision point, compare rollback's outcomes with continue, reset_context and restart. Use the step-20 and early points after step 10 only: at the first point rollback is restart. Do this on the earlier stages and on the SWE-bench Pro batch. If rollback almost never wins, a finer rollback would likely not change the conclusions. If it does win, a cheap follow-up is one extra "rollback 5 steps" arm at step 20 on a subset of tasks (about 30 calls per task).
- **Write-up:** POMDP section, results (the three figures plus the λ = 10 table), limitations (24 tasks, labels by outcome, one model, and the rollback limitation below).
  - **Rollback limitation:** rollback goes back exactly one checkpoint, and checkpoints are every 10 steps. So it can't go back to an arbitrary turn. At the first decision point it is the same as restart, and from step 20 it also discards the good steps after step 10. The schedule was chosen for budget, not for where agents go wrong. Every rollback target would be its own action, and our samples (about 24 tasks × 3 repeats) can't support more actions. Report this as a coarse test of rollback, not of rollback in general. A natural extension is a single rollback action whose target is chosen from what's observed (for example, the last checkpoint where visible tests passed).

## Who does what (Jo's split, proposed)

1. **Model fit:** check the label rule and the shrinkage. → `pomdp.fit`
2. **Belief policy:** check the exact vs. QMDP logic; run the held-out evaluation once the team approves. → `BeliefPolicy`
3. **Figures:** polish the three figures for the paper. → `report_nov25.figures`
