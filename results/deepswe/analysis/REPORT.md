# DeepSWE: the Dec 1 analyses

AI-generated (Claude). Offline, no model calls. `python -m policies.deepswe` on `runs/deepswe-full/*-*` (20 tasks, 39 decision points; 60-step cap, decision points at 20 and 40, 20-step branches). Same code as `results/headroom` and `results/voi`; the voi numbers are cross-checked against `results/progress/deepswe-full` (220 comparisons, all equal). Intervals: paired task bootstrap, 95%, 2,000 draws, seed 238.

## Bound on any policy (λ = 0)

| | Success |
|---|---:|
| always-continue | 0.433 |
| oracle, in-sample (choose and score on the same repeats) | 0.567 |
| oracle, cross-fit (choose on 2 repeats, score on the 3rd) | 0.433 |
| oracle, cross-fit, ties go to continue | 0.500 |

In-sample oracle − best baseline: +0.133 [+0.033, +0.267]. Cross-fit oracle − best baseline: +0.000 [-0.117, +0.150] (best baseline: always-continue). Tasks where every action fails at every decision point: 6 of 20.

## Value of perfect state information (true progress state, chosen per state)

| λ | Always-continue reward | Recovery: perfect state − always-continue | Stopping: perfect state − always-continue | Best observable (stopping) |
|---|---:|---:|---:|---|
| 0 | 0.433 | -0.083 [-0.217, +0.000] | +0.000 [+0.000, +0.000] | always-continue +0.000 |
| 1 | 0.207 | -0.036 [-0.164, +0.065] | -0.010 [-0.096, +0.045] | accept-submit +0.010 |
| 3 | -0.247 | +0.259 [+0.109, +0.400] | +0.192 [-0.001, +0.374] | stopNB-rich +0.224 |
| 10 | -1.833 | +1.458 [+0.964, +1.999] | +1.360 [+0.777, +1.990] | fixed-stop +1.360 |

States at the decision points: broken 6, done 7, none 6, partial 20. Always-continue costs $0.227 per task on average (DeepSWE runs are long), so from λ ≈ 3 on, rules that ignore the state (stop or reset at a fixed point) do as well as perfect state information.

## Detecting "already done" (unsubmitted points, leave-one-task-out naive Bayes)

AUC 0.73 [0.63, 0.86] (5 done of 31 points). The harness ran no visible tests on DeepSWE (every decision point is `no_tests`), so the controller sees only the agent's own commands and whether it submitted.

## Continue vs full restart at equal step budget

Equal horizon (base run reached step 40; both arms may run to step 60): continue_to_end − restart_full +0.264 [+0.056, +0.486] (24 points, 12 tasks).
restart_full longer (base run submitted early; restart_full gets more steps): -0.067 [-0.156, +0.000] (15 points, 8 tasks).
Continue from a solved state: success 1.000 over 7 points.

Tasks that only starting over solves (every continue/reset repeat fails, some restart passes): 5: bandit-incremental-cache-control (3/9), drizzle-orm-window-function-builders (3/12), goreleaser-retry-publish-auditing (1/9), kea-atomic-signal-selectors (1/12), langchain-request-coalescing (2/9).
Restart helps these tasks in hindsight. Choosing each point's action on two repeats and scoring it on the third gains nothing over always-continue overall (0.433; interval above), or +0.067 when ties go to continue (no interval computed).
