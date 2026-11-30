# Handoff, Nov 20: stage 2 complete on all 24 dev tasks

Prepared by Claude Code for the team (Mohammed's session). Code and data are on branch `restart-full-budget`, PR #30 into `main`.

## What was done (Nov 18–20)

- **Restart with the remaining step budget** (Jo's answer on #28): a new extra arm, `restart_full`. It starts from the original files with a fresh history and gets the rest of the 30-step cap (20 steps at step 10) instead of 10 steps.
  - The 10-step restart stays the main, cost-matched comparison.
  - At step 20 only 10 steps are left, so the arm is exactly restart and reuses restart's samples.
  - Details: `docs/STAGE2_PLAN.md`, last section.
- **Caps** (approved by Andres): 10,000 calls and $30 in total, and 340 calls per run (up from 230). The driver now refuses a stage whose worst case exceeds the per-run cap, instead of stopping partway.
- **Runs:**
  - Stage 2 ran on the remaining 14 dev tasks, with the new arm included.
  - The new arm was added to the first 10 tasks from their saved decision points (stage `stage2-restart-full`), with no new base trajectories.
  - All 24 runs completed, in the Lima VM (same environment as Nov 12), with 6 parallel workers. Each worker's spend log was seeded with the team ledger and capped at 1/6 of what was left; the logs were merged in timestamp order.
- **Spend:** 3,384 new calls, $2.22. Team total: **5,748 calls, $3.48** of 10,000 / $30.
  - Wall times in the report include about 9 hours when the Mac slept (Nov 20, 01:00–10:53). Calls and outcomes are unaffected.
- **Tests:** 49/49 pass in the VM. Two fixes:
  - The early-submit test, broken since the Nov 12 resume fix (the nudge is now a tool result).
  - The zero-cap tests Jo flagged.

## Results (all 24 dev tasks; `runs/stage2-issues/REPORT.md`)

**Unsolved decision points (stopping there fails the hidden tests): 12, across 7 tasks.** The 7 tasks are databricks-1428, moto-9841, pygraphistry-1277, hermes-webui-2056, click-3239, fromager-1124 and sqlfluff-7622. In 22 of the 42 decision points, actions lead to different expected outcomes.

**Mean held-out success by decision point and action**

| | continue | reset | rollback | restart (10) | restart_full | stop |
|---|---:|---:|---:|---:|---:|---:|
| step 10 (18 tasks) | 0.69 | 0.70 | 0.35 | 0.35 | 0.59 | 0.61 |
| step 20 (6 tasks) | 0.67 | 0.61 | 0.56 | 0.11 | 0.11 | 0.67 |
| early submit/exit (18) | 0.83 | 0.83 | 0.82 | 0.63 | 0.72 | 0.83 |

**Baselines**

| Baseline | Success | False acceptance | Tokens | Cost ($) |
|---|---:|---:|---:|---:|
| always-continue | 0.792 | 0.208 | 328k | 0.0118 |
| stop-on-submit-and-visible-pass | 0.792 | 0.208 | 298k | 0.0108 |
| fixed-reset_context | 0.778 | 0.194 | 182k | 0.0095 |
| reset-at-last | 0.778 | 0.208 | 286k | 0.0117 |
| restart-after-2-failures | 0.736 | 0.208 | 328k | 0.0120 |
| fixed-stop | 0.708 | 0.208 | 110k | 0.0060 |
| fixed-restart_full | 0.681 | 0.278 | 349k | 0.0153 |
| fixed-restart / fixed-rollback | 0.500 | 0.403 | 217k | 0.0117 |

**What stands out**
- **Restart:** the extra steps help. At step 10, restart goes from 0.35 to 0.59, but it is still below continue and reset. It is also the most expensive baseline.
- **Reset context** is nearly as good as always-continue with 44% fewer tokens. That makes it the cheapest strong baseline.
- **Stop on submit + visible pass** matches always-continue with 9% fewer tokens. On 10 tasks the saving was 16%.
- **Fixed-rollback = fixed-restart** by construction: at the first decision point, rollback goes back to the start, which is a restart. At step 20 they do differ (0.56 vs. 0.11). This should be said in the final report.
- **Visible tests are not informative in the pooled data.** Across 582 graded end states, hidden success is 64% when visible tests pass (312/485) and 71% when they fail (69/97). On the first 10 tasks it was 79% vs. 69%.
  - The end states cluster by task, so this may be a few tasks where visible tests fail for unrelated reasons.
  - **Check it per task before fitting O.** It matters directly for the observation model.

## Next (deadline Wed Nov 25: fit T and O, compare the POMDP vs. baselines)

Jo proposed splitting the work three ways:

1. **Fit the model.**
   - Label each decision point's hidden status q from which action succeeds there, as in the status update.
   - Estimate O(o | h) and T(h' | h, a) with leave-one-task-out.
   - Do the per-task visible-test check above first.
2. **Belief policy.**
   - Bayes belief update over the 8 hidden states.
   - Exact backward induction (at most 3 decision points) and QMDP.
   - Plug both into `policies/evaluate.py` as policies, so they are compared with the baselines on the same episodes.
3. **Figures.**
   - The success–cost frontier over λ (the `--lambdas` sweep in the evaluator).
   - Success by decision point and action.
   - Visible vs. hidden test agreement.

Open decisions for the team:
- **More tasks.** Only 7 of 24 tasks ever got stuck. The 167 Feb–Mar 2026 candidates have all been screened by our selection rule already, so more data means loosening the rule or adding a newer SWE-rebench month.
- **Held-out tasks** (9): run once at the end, after the policy is fixed. That is at most about 3,000 calls (9 × 337), within the 4,252 left under the cap.
- **Merging PR #30.**

## Reproducing

```sh
python -m policies.evaluate runs/stage2-issues/stage2-issues-* --supplements runs/stage2-restart-full
python -m harness.pilot_report runs/stage2-issues      # regenerates REPORT.md with the merged arm
```
