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

## What's left (Dec 4 report)

- **Held-out evaluation, once:** 9 tasks, at most about 3,000 calls, within the 4,252 left under the cap.
  - The policy is now fixed: `pomdp.py` with the main observation.
  - The baselines and the POMDP would be scored on them the same way.
  - Needs a go from the team: it's API spend, and it can be run only once.
- **More stuck tasks would help more than anything else.** Options:
  - loosen the selection rule;
  - add a newer SWE-rebench month;
  - give a harder step budget (fewer steps) so more tasks get stuck. This is a design change.
- **Sensitivity checks**, offline and cheap:
  - shrinkage strength (`alpha`, `beta` in `fit`);
  - the tie-break in the q labels;
  - labeling hopeless points separately from X.
- **Write-up:** POMDP section, results (the three figures plus the λ = 10 table), limitations (24 tasks, labels by outcome, one model).

## Who does what (Jo's split, proposed)

1. **Model fit:** check the label rule and the shrinkage. → `pomdp.fit`
2. **Belief policy:** check the exact vs. QMDP logic; run the held-out evaluation once the team approves. → `BeliefPolicy`
3. **Figures:** polish the three figures for the paper. → `report_nov25.figures`
