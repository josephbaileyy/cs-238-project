# Action structure at equal step budget

AI-generated (Claude). No model calls. Command: `python -m policies.structure` (with `~/.cache/cs238/venvs/harness/bin/python`, from the repo root). Every number below is printed by `policies/structure.py`; `results.json` holds the same numbers. Success = held-out tests pass (fixed checker).

## 0. Reproduction and step budgets

The script stops with an error unless always-continue and the in-sample oracle reproduce `results/progress/<dataset>/results.json` (lambda 0), its per-state means reproduce the dev reports' `success_by_state`, and its cross-fit oracle reproduces `results/headroom/results.json`.

| Dataset | Points | Tasks | always-continue (here / report) | oracle (here / report) | states done/partial/none/broken | base runs reaching step 20 | equal-horizon points |
|---|---:|---:|---:|---:|---|---:|---:|
| nov25-dev | 42 | 24 | 0.792 / 0.792 | 0.819 / 0.819 | 30/4/6/2 | 6 | 12 |
| nov25-heldout | 17 | 9 | 0.111 / 0.111 | 0.259 / 0.259 | 1/2/12/2 | 0 | 0 |
| swepro-hard | 45 | 24 | 0.597 / 0.597 | 0.681 / 0.681 | 19/10/15/1 | 11 | 22 |
| swepro-hard2 | 46 | 24 | 0.917 / 0.917 | 0.931 / 0.931 | 30/8/7/1 | 9 | 18 |
| swepro-heldout | 9 | 5 | 0.800 / 0.800 | 0.800 / 0.800 | 8/1/0/0 | 1 | 2 |

Steps each arm may take after a decision point at step s (cap 30, 10-step branches):

| Arm | Keeps | Steps after the point |
|---|---|---|
| continue (10-step) | files + history | 10 |
| reset_context | files | 10 |
| rollback (not at the first point, where it is restart) | previous checkpoint's files + history | 10 |
| restart | nothing | 10 |
| restart_full | nothing | 30 - s (restart's samples when 30 - s <= 10) |
| continue_to_end (= always-continue from here) | files + history | (step of the last decision point - s) + 10 |
| stop | files | 0 |

continue_to_end and restart_full get the same horizon only when the base run reached step 20 (then both end at step 30). When the base run ended with an early submit at step t < 20, always-continue rejects the submit and gets one 10-step continue branch, so it ends at t + 10 while restart_full ends at 30: restart_full gets 20 - t more steps. Those points are reported separately as 'restart_full longer'. The scratchpad analysis called always-continue 'the same remaining budget' at every point; that holds only at the equal-horizon points.

## 1. Work preservation

Claim tested: at equal budget, success falls with how much state an action discards. Order by state kept: continue (files + history) > reset_context (files) > rollback (previous checkpoint's files + history) > restart (nothing); and continue_to_end (files + history) > restart_full (nothing) over the rest of the run. Point-level means (each decision point counts once), 95% interval resampling tasks. A comparison cell reads `diff [95%] (n points, a better / tie / b better)`, diff = success(a) - success(b) at the same decision points; positive supports the claim.

### Summary (pooled over the five datasets)

| Comparison | Budget | done | not done (partial + none + broken) |
|---|---|---|---|
| continue - reset_context | 10 steps each | +0.015 [+0.000, +0.034] (n 88, 3/85/0) | +0.085 [+0.019, +0.150] (n 71, 14/53/4) |
| reset_context - rollback | 10 steps each | +0.030 [+0.000, +0.087] (n 45, 2/43/0) | +0.012 [-0.067, +0.099] (n 28, 2/23/3) |
| rollback - restart | 10 steps each | +0.444 [+0.326, +0.553] (n 45, 31/14/0) | +0.060 [-0.044, +0.167] (n 28, 5/22/1) |
| continue - rollback | 10 steps each | +0.037 [+0.000, +0.098] (n 45, 3/42/0) | +0.107 [-0.012, +0.229] (n 28, 5/21/2) |
| continue - restart | 10 steps each | +0.383 [+0.282, +0.491] (n 88, 51/37/0) | +0.202 [+0.088, +0.320] (n 71, 22/46/3) |
| continue_to_end - restart_full | to step 30 for both (equal horizon) | +0.583 [+0.472, +0.719] (n 24, 19/5/0) | +0.344 [+0.106, +0.570] (n 30, 14/15/1) |
| continue_to_end - restart_full | to step 30, non-final points only (20 steps each) | +0.167 [+0.042, +0.333] (n 8, 3/5/0) | +0.281 [+0.078, +0.467] (n 19, 9/9/1) |
| continue_to_end - restart_full | restart_full has more steps (unequal) | +0.182 [+0.091, +0.281] (n 64, 23/41/0) | -0.065 [-0.167, +0.022] (n 41, 3/32/6) |
| restart_full - restart (budget effect, same start) | more than 10 vs. 10 steps | +0.111 [+0.029, +0.197] (n 72, 22/42/8) | +0.194 [+0.103, +0.292] (n 60, 20/39/1) |

Points where the 10-step order continue >= reset_context >= rollback >= restart holds (ties count as holding; 'flat' = every 10-step arm has the same success, so the order holds trivially): done 87/88 (0.99), 36 flat, 51/52 of the rest; partial 21/25 (0.84), 15 flat, 6/10 of the rest; none 36/40 (0.90), 25 flat, 11/15 of the rest; broken 6/6 (1.00), 4 flat, 2/2 of the rest; not_done 63/71 (0.89), 44 flat, 19/27 of the rest.

### nov25-dev

| State | Points | continue | reset_context | rollback | restart | stop | continue_to_end | restart_full | order holds / flat |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| done | 30 | 1.00 (30) | 0.99 (30) | 0.95 (13) | 0.61 (30) | 1.00 (30) | 1.00 (30) | 0.77 (30) | 30/30, 12 flat |
| partial | 4 | 0.00 (4) | 0.08 (4) | 0.00 (2) | 0.00 (4) | 0.00 (4) | 0.00 (4) | 0.17 (4) | 3/4, 3 flat |
| none | 6 | 0.22 (6) | 0.22 (6) | 0.00 (2) | 0.00 (6) | 0.00 (6) | 0.33 (6) | 0.11 (6) | 5/6, 4 flat |
| broken | 2 | 0.00 (2) | 0.00 (2) | 0.00 (1) | 0.00 (2) | 0.00 (2) | 0.00 (2) | 0.00 (2) | 2/2, 2 flat |
| not_done | 12 | 0.11 (12) | 0.14 (12) | 0.00 (5) | 0.00 (12) | 0.00 (12) | 0.17 (12) | 0.11 (12) | 10/12, 9 flat |
| all | 42 | 0.75 (42) | 0.75 (42) | 0.69 (18) | 0.44 (42) | 0.71 (42) | 0.76 (42) | 0.58 (42) | 40/42, 21 flat |

(continue_to_end and restart_full means here mix budgets; use the paired comparisons below.)

10-step branches (equal budget):

| State | continue - reset_context | reset_context - rollback | rollback - restart | continue - rollback | continue - restart |
|---|---|---|---|---|---|
| done | +0.011 [+0.000, +0.037] (n 30, 1/29/0) | +0.026 [+0.000, +0.077] (n 13, 1/12/0) | +0.462 [+0.282, +0.641] (n 13, 10/3/0) | +0.051 [+0.000, +0.128] (n 13, 2/11/0) | +0.389 [+0.214, +0.556] (n 30, 18/12/0) |
| partial | -0.083 [-0.167, +0.000] (n 4, 0/3/1) | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | +0.000 [+0.000, +0.000] (n 4, 0/4/0) |
| none | +0.000 [-0.200, +0.200] (n 6, 1/4/1) | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | +0.222 [+0.000, +0.667] (n 6, 2/4/0) |
| broken | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | +0.000 [+0.000, +0.000] (n 2, 0/2/0) |
| not_done | -0.028 [-0.121, +0.067] (n 12, 1/9/2) | +0.000 [+0.000, +0.000] (n 5, 0/5/0) | +0.000 [+0.000, +0.000] (n 5, 0/5/0) | +0.000 [+0.000, +0.000] (n 5, 0/5/0) | +0.111 [+0.000, +0.333] (n 12, 2/10/0) |
| all | +0.000 [-0.033, +0.043] (n 42, 2/38/2) | +0.019 [+0.000, +0.056] (n 18, 1/17/0) | +0.333 [+0.185, +0.500] (n 18, 10/8/0) | +0.037 [+0.000, +0.093] (n 18, 2/16/0) | +0.310 [+0.159, +0.468] (n 42, 20/22/0) |

Rest of the run, continue_to_end - restart_full. 'Equal horizon': both may run to step 30 (the base run reached step 20; at cp20 both get 10 steps and restart_full is restart). 'Non-final': the equal-horizon points before the last decision point (20 steps each). 'restart_full longer': restart_full had more steps (mean extra steps in the next column). Last column: the budget effect at a fixed start, restart_full - restart (both from the original files; restart_full with more than 10 steps).

| State | equal horizon | of which non-final | restart_full longer | extra steps | restart_full - restart |
|---|---|---|---|---:|---|
| done | +0.556 [+0.286, +1.000] (n 6, 4/2/0) | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | +0.153 [+0.028, +0.306] (n 24, 7/17/0) | 6.9 | +0.179 [+0.058, +0.298] (n 26, 11/13/2) |
| partial | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | -0.333 [-0.333, -0.333] (n 2, 0/1/1) | 7.0 | +0.222 [+0.000, +0.333] (n 3, 1/2/0) |
| none | +0.333 [+0.000, +1.000] (n 4, 2/2/0) | +0.444 [+0.000, +1.000] (n 3, 2/1/0) | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | 8.0 | +0.133 [+0.000, +0.500] (n 5, 1/4/0) |
| broken | - | - | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | 5.0 | +0.000 [+0.000, +0.000] (n 2, 0/2/0) |
| not_done | +0.222 [+0.000, +0.667] (n 6, 2/4/0) | +0.333 [+0.000, +0.750] (n 4, 2/2/0) | -0.111 [-0.333, +0.000] (n 6, 0/5/1) | 6.7 | +0.133 [+0.000, +0.296] (n 10, 2/8/0) |
| all | +0.389 [+0.111, +0.694] (n 12, 6/6/0) | +0.222 [+0.000, +0.556] (n 6, 2/4/0) | +0.100 [-0.021, +0.235] (n 30, 7/22/1) | 6.9 | +0.167 [+0.072, +0.270] (n 36, 13/21/2) |

### nov25-heldout

| State | Points | continue | reset_context | rollback | restart | stop | continue_to_end | restart_full | order holds / flat |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| done | 1 | 1.00 (1) | 1.00 (1) | - (0) | 1.00 (1) | 1.00 (1) | 1.00 (1) | 1.00 (1) | 1/1, 1 flat |
| partial | 2 | 0.00 (2) | 0.00 (2) | 0.00 (1) | 0.00 (2) | 0.00 (2) | 0.00 (2) | 0.00 (2) | 2/2, 2 flat |
| none | 12 | 0.03 (12) | 0.03 (12) | 0.06 (6) | 0.00 (12) | 0.00 (12) | 0.00 (12) | 0.14 (12) | 11/12, 10 flat |
| broken | 2 | 0.00 (2) | 0.00 (2) | 0.00 (1) | 0.00 (2) | 0.00 (2) | 0.00 (2) | 0.00 (2) | 2/2, 2 flat |
| not_done | 16 | 0.02 (16) | 0.02 (16) | 0.04 (8) | 0.00 (16) | 0.00 (16) | 0.00 (16) | 0.10 (16) | 15/16, 14 flat |
| all | 17 | 0.08 (17) | 0.08 (17) | 0.04 (8) | 0.06 (17) | 0.06 (17) | 0.06 (17) | 0.16 (17) | 16/17, 15 flat |

(continue_to_end and restart_full means here mix budgets; use the paired comparisons below.)

10-step branches (equal budget):

| State | continue - reset_context | reset_context - rollback | rollback - restart | continue - rollback | continue - restart |
|---|---|---|---|---|---|
| done | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | - | - | - | +0.000 [+0.000, +0.000] (n 1, 0/1/0) |
| partial | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | +0.000 [+0.000, +0.000] (n 2, 0/2/0) |
| none | +0.000 [+0.000, +0.000] (n 12, 1/10/1) | +0.000 [+0.000, +0.000] (n 6, 0/6/0) | +0.056 [+0.000, +0.167] (n 6, 1/5/0) | -0.056 [-0.167, +0.000] (n 6, 0/5/1) | +0.028 [+0.000, +0.083] (n 12, 1/11/0) |
| broken | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | +0.000 [+0.000, +0.000] (n 2, 0/2/0) |
| not_done | +0.000 [+0.000, +0.000] (n 16, 1/14/1) | +0.000 [+0.000, +0.000] (n 8, 0/8/0) | +0.042 [+0.000, +0.125] (n 8, 1/7/0) | -0.042 [-0.125, +0.000] (n 8, 0/7/1) | +0.021 [+0.000, +0.062] (n 16, 1/15/0) |
| all | +0.000 [+0.000, +0.000] (n 17, 1/15/1) | +0.000 [+0.000, +0.000] (n 8, 0/8/0) | +0.042 [+0.000, +0.125] (n 8, 1/7/0) | -0.042 [-0.125, +0.000] (n 8, 0/7/1) | +0.020 [+0.000, +0.059] (n 17, 1/16/0) |

Rest of the run, continue_to_end - restart_full. 'Equal horizon': both may run to step 30 (the base run reached step 20; at cp20 both get 10 steps and restart_full is restart). 'Non-final': the equal-horizon points before the last decision point (20 steps each). 'restart_full longer': restart_full had more steps (mean extra steps in the next column). Last column: the budget effect at a fixed start, restart_full - restart (both from the original files; restart_full with more than 10 steps).

| State | equal horizon | of which non-final | restart_full longer | extra steps | restart_full - restart |
|---|---|---|---|---:|---|
| done | - | - | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | 11.0 | +0.000 [+0.000, +0.000] (n 1, 0/1/0) |
| partial | - | - | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | 2.0 | +0.000 [+0.000, +0.000] (n 2, 0/2/0) |
| none | - | - | -0.139 [-0.361, +0.000] (n 12, 0/9/3) | 4.8 | +0.139 [+0.000, +0.361] (n 12, 3/9/0) |
| broken | - | - | +0.000 [+0.000, +0.000] (n 2, 0/2/0) | 2.0 | +0.000 [+0.000, +0.000] (n 2, 0/2/0) |
| not_done | - | - | -0.104 [-0.271, +0.000] (n 16, 0/13/3) | 4.1 | +0.104 [+0.000, +0.271] (n 16, 3/13/0) |
| all | - | - | -0.098 [-0.255, +0.000] (n 17, 0/14/3) | 4.5 | +0.098 [+0.000, +0.255] (n 17, 3/14/0) |

### swepro-hard

| State | Points | continue | reset_context | rollback | restart | stop | continue_to_end | restart_full | order holds / flat |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| done | 19 | 1.00 (19) | 0.98 (19) | 1.00 (11) | 0.51 (19) | 1.00 (19) | 1.00 (19) | 0.58 (19) | 19/19, 5 flat |
| partial | 10 | 0.27 (10) | 0.13 (10) | 0.06 (6) | 0.10 (10) | 0.00 (10) | 0.27 (10) | 0.20 (10) | 8/10, 6 flat |
| none | 15 | 0.20 (15) | 0.18 (15) | 0.11 (3) | 0.11 (15) | 0.00 (15) | 0.36 (15) | 0.24 (15) | 13/15, 9 flat |
| broken | 1 | 1.00 (1) | 1.00 (1) | 0.33 (1) | 0.00 (1) | 0.00 (1) | 1.00 (1) | 0.00 (1) | 1/1, 0 flat |
| not_done | 26 | 0.26 (26) | 0.19 (26) | 0.10 (10) | 0.10 (26) | 0.00 (26) | 0.35 (26) | 0.22 (26) | 22/26, 15 flat |
| all | 45 | 0.57 (45) | 0.53 (45) | 0.57 (21) | 0.27 (45) | 0.42 (45) | 0.62 (45) | 0.37 (45) | 41/45, 20 flat |

(continue_to_end and restart_full means here mix budgets; use the paired comparisons below.)

10-step branches (equal budget):

| State | continue - reset_context | reset_context - rollback | rollback - restart | continue - rollback | continue - restart |
|---|---|---|---|---|---|
| done | +0.018 [+0.000, +0.056] (n 19, 1/18/0) | +0.000 [+0.000, +0.000] (n 11, 0/11/0) | +0.545 [+0.333, +0.758] (n 11, 9/2/0) | +0.000 [+0.000, +0.000] (n 11, 0/11/0) | +0.491 [+0.315, +0.667] (n 19, 14/5/0) |
| partial | +0.133 [-0.111, +0.433] (n 10, 3/6/1) | -0.056 [-0.167, +0.000] (n 6, 0/5/1) | +0.056 [+0.000, +0.167] (n 6, 1/5/0) | +0.222 [+0.000, +0.444] (n 6, 2/4/0) | +0.167 [-0.167, +0.542] (n 10, 3/6/1) |
| none | +0.022 [+0.000, +0.077] (n 15, 1/14/0) | -0.111 [-0.333, +0.000] (n 3, 0/2/1) | -0.222 [-0.667, +0.000] (n 3, 0/2/1) | -0.111 [-0.333, +0.000] (n 3, 0/2/1) | +0.089 [-0.078, +0.310] (n 15, 4/9/2) |
| broken | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | +0.667 [+0.667, +0.667] (n 1, 1/0/0) | +0.333 [+0.333, +0.333] (n 1, 1/0/0) | +0.667 [+0.667, +0.667] (n 1, 1/0/0) | +1.000 [+1.000, +1.000] (n 1, 1/0/0) |
| not_done | +0.064 [-0.048, +0.179] (n 26, 4/21/1) | +0.000 [-0.133, +0.167] (n 10, 1/7/2) | +0.000 [-0.167, +0.133] (n 10, 2/7/1) | +0.167 [-0.033, +0.400] (n 10, 3/6/1) | +0.154 [-0.036, +0.347] (n 26, 8/15/3) |
| all | +0.044 [-0.022, +0.114] (n 45, 5/39/1) | +0.000 [-0.063, +0.095] (n 21, 1/18/2) | +0.286 [+0.111, +0.476] (n 21, 11/9/1) | +0.079 [-0.016, +0.190] (n 21, 3/17/1) | +0.296 [+0.140, +0.447] (n 45, 22/20/3) |

Rest of the run, continue_to_end - restart_full. 'Equal horizon': both may run to step 30 (the base run reached step 20; at cp20 both get 10 steps and restart_full is restart). 'Non-final': the equal-horizon points before the last decision point (20 steps each). 'restart_full longer': restart_full had more steps (mean extra steps in the next column). Last column: the budget effect at a fixed start, restart_full - restart (both from the original files; restart_full with more than 10 steps).

| State | equal horizon | of which non-final | restart_full longer | extra steps | restart_full - restart |
|---|---|---|---|---:|---|
| done | +0.500 [+0.394, +0.667] (n 10, 7/3/0) | +0.167 [+0.000, +0.500] (n 4, 1/3/0) | +0.333 [+0.042, +0.700] (n 9, 5/4/0) | 5.7 | +0.103 [-0.133, +0.417] (n 13, 4/6/3) |
| partial | +0.333 [+0.000, +0.750] (n 4, 2/2/0) | +0.333 [+0.333, +0.333] (n 1, 1/0/0) | -0.111 [-0.600, +0.200] (n 6, 1/4/1) | 6.3 | +0.143 [+0.000, +0.400] (n 7, 2/5/0) |
| none | +0.238 [+0.000, +0.611] (n 7, 2/5/0) | +0.278 [+0.000, +0.611] (n 6, 2/4/0) | +0.000 [-0.100, +0.143] (n 8, 1/6/1) | 7.1 | +0.143 [-0.042, +0.361] (n 14, 5/8/1) |
| broken | +1.000 [+1.000, +1.000] (n 1, 1/0/0) | - | - | - | - |
| not_done | +0.333 [+0.026, +0.667] (n 12, 5/7/0) | +0.286 [+0.048, +0.571] (n 7, 3/4/0) | -0.048 [-0.273, +0.118] (n 14, 2/10/2) | 6.8 | +0.143 [+0.000, +0.298] (n 21, 7/13/1) |
| all | +0.409 [+0.227, +0.606] (n 22, 12/10/0) | +0.242 [+0.061, +0.455] (n 11, 4/7/0) | +0.101 [-0.091, +0.307] (n 23, 7/14/2) | 6.3 | +0.127 [-0.011, +0.292] (n 34, 11/19/4) |

### swepro-hard2

| State | Points | continue | reset_context | rollback | restart | stop | continue_to_end | restart_full | order holds / flat |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| done | 30 | 1.00 (30) | 0.98 (30) | 0.94 (17) | 0.60 (30) | 1.00 (30) | 1.00 (30) | 0.68 (30) | 29/30, 11 flat |
| partial | 8 | 0.62 (8) | 0.38 (8) | 0.27 (5) | 0.04 (8) | 0.00 (8) | 0.62 (8) | 0.25 (8) | 7/8, 3 flat |
| none | 7 | 0.52 (7) | 0.29 (7) | - (0) | 0.10 (7) | 0.00 (7) | 0.86 (7) | 0.57 (7) | 7/7, 2 flat |
| broken | 1 | 1.00 (1) | 0.00 (1) | - (0) | 0.00 (1) | 0.00 (1) | 1.00 (1) | 0.67 (1) | 1/1, 0 flat |
| not_done | 16 | 0.60 (16) | 0.31 (16) | 0.27 (5) | 0.06 (16) | 0.00 (16) | 0.75 (16) | 0.42 (16) | 15/16, 5 flat |
| all | 46 | 0.86 (46) | 0.75 (46) | 0.79 (22) | 0.41 (46) | 0.65 (46) | 0.91 (46) | 0.59 (46) | 44/46, 16 flat |

(continue_to_end and restart_full means here mix budgets; use the paired comparisons below.)

10-step branches (equal budget):

| State | continue - reset_context | reset_context - rollback | rollback - restart | continue - rollback | continue - restart |
|---|---|---|---|---|---|
| done | +0.022 [+0.000, +0.069] (n 30, 1/29/0) | +0.059 [+0.000, +0.176] (n 17, 1/16/0) | +0.431 [+0.255, +0.608] (n 17, 11/6/0) | +0.059 [+0.000, +0.176] (n 17, 1/16/0) | +0.400 [+0.242, +0.568] (n 30, 18/12/0) |
| partial | +0.250 [+0.033, +0.571] (n 8, 3/5/0) | +0.067 [-0.200, +0.400] (n 5, 1/3/1) | +0.267 [+0.000, +0.667] (n 5, 2/3/0) | +0.333 [+0.000, +0.733] (n 5, 2/3/0) | +0.583 [+0.242, +0.952] (n 8, 5/3/0) |
| none | +0.238 [+0.095, +0.429] (n 7, 4/3/0) | - | - | - | +0.429 [+0.143, +0.714] (n 7, 5/2/0) |
| broken | +1.000 [+1.000, +1.000] (n 1, 1/0/0) | - | - | - | +1.000 [+1.000, +1.000] (n 1, 1/0/0) |
| not_done | +0.292 [+0.133, +0.467] (n 16, 8/8/0) | +0.067 [-0.200, +0.400] (n 5, 1/3/1) | +0.267 [+0.000, +0.667] (n 5, 2/3/0) | +0.333 [+0.000, +0.733] (n 5, 2/3/0) | +0.542 [+0.333, +0.769] (n 16, 11/5/0) |
| all | +0.116 [+0.050, +0.186] (n 46, 9/37/0) | +0.061 [-0.030, +0.182] (n 22, 2/19/1) | +0.394 [+0.227, +0.576] (n 22, 13/9/0) | +0.121 [+0.000, +0.258] (n 22, 3/19/0) | +0.449 [+0.295, +0.596] (n 46, 29/17/0) |

Rest of the run, continue_to_end - restart_full. 'Equal horizon': both may run to step 30 (the base run reached step 20; at cp20 both get 10 steps and restart_full is restart). 'Non-final': the equal-horizon points before the last decision point (20 steps each). 'restart_full longer': restart_full had more steps (mean extra steps in the next column). Last column: the budget effect at a fixed start, restart_full - restart (both from the original files; restart_full with more than 10 steps).

| State | equal horizon | of which non-final | restart_full longer | extra steps | restart_full - restart |
|---|---|---|---|---:|---|
| done | +0.778 [+0.500, +1.000] (n 6, 6/0/0) | +0.333 [+0.333, +0.333] (n 1, 1/0/0) | +0.208 [+0.083, +0.346] (n 24, 11/13/0) | 5.5 | +0.093 [-0.013, +0.222] (n 25, 7/16/2) |
| partial | +0.600 [+0.200, +1.000] (n 5, 3/2/0) | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | +0.000 [+0.000, +0.000] (n 3, 0/3/0) | 6.3 | +0.417 [+0.000, +1.000] (n 4, 2/2/0) |
| none | +0.278 [-0.056, +0.667] (n 6, 3/2/1) | +0.278 [-0.056, +0.667] (n 6, 3/2/1) | +0.333 [+0.333, +0.333] (n 1, 1/0/0) | 5.0 | +0.476 [+0.190, +0.762] (n 7, 5/2/0) |
| broken | +0.333 [+0.333, +0.333] (n 1, 1/0/0) | +0.333 [+0.333, +0.333] (n 1, 1/0/0) | - | - | +0.667 [+0.667, +0.667] (n 1, 1/0/0) |
| not_done | +0.417 [+0.061, +0.718] (n 12, 7/4/1) | +0.250 [+0.000, +0.542] (n 8, 4/3/1) | +0.083 [+0.000, +0.333] (n 4, 1/3/0) | 6.0 | +0.472 [+0.250, +0.727] (n 12, 8/4/0) |
| all | +0.537 [+0.333, +0.722] (n 18, 13/4/1) | +0.259 [+0.037, +0.519] (n 9, 5/3/1) | +0.190 [+0.080, +0.321] (n 28, 12/16/0) | 5.6 | +0.216 [+0.100, +0.354] (n 37, 15/20/2) |

### swepro-heldout

| State | Points | continue | reset_context | rollback | restart | stop | continue_to_end | restart_full | order holds / flat |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| done | 8 | 1.00 (8) | 1.00 (8) | 1.00 (4) | 0.92 (8) | 1.00 (8) | 1.00 (8) | 0.88 (8) | 8/8, 7 flat |
| partial | 1 | 0.00 (1) | 0.00 (1) | - (0) | 0.00 (1) | 0.00 (1) | 0.00 (1) | 0.00 (1) | 1/1, 1 flat |
| not_done | 1 | 0.00 (1) | 0.00 (1) | - (0) | 0.00 (1) | 0.00 (1) | 0.00 (1) | 0.00 (1) | 1/1, 1 flat |
| all | 9 | 0.89 (9) | 0.89 (9) | 1.00 (4) | 0.81 (9) | 0.89 (9) | 0.89 (9) | 0.78 (9) | 9/9, 8 flat |

(continue_to_end and restart_full means here mix budgets; use the paired comparisons below.)

10-step branches (equal budget):

| State | continue - reset_context | reset_context - rollback | rollback - restart | continue - rollback | continue - restart |
|---|---|---|---|---|---|
| done | +0.000 [+0.000, +0.000] (n 8, 0/8/0) | +0.000 [+0.000, +0.000] (n 4, 0/4/0) | +0.167 [+0.000, +0.500] (n 4, 1/3/0) | +0.000 [+0.000, +0.000] (n 4, 0/4/0) | +0.083 [+0.000, +0.250] (n 8, 1/7/0) |
| partial | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | - | - | - | +0.000 [+0.000, +0.000] (n 1, 0/1/0) |
| not_done | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | - | - | - | +0.000 [+0.000, +0.000] (n 1, 0/1/0) |
| all | +0.000 [+0.000, +0.000] (n 9, 0/9/0) | +0.000 [+0.000, +0.000] (n 4, 0/4/0) | +0.167 [+0.000, +0.500] (n 4, 1/3/0) | +0.000 [+0.000, +0.000] (n 4, 0/4/0) | +0.074 [+0.000, +0.222] (n 9, 1/8/0) |

Rest of the run, continue_to_end - restart_full. 'Equal horizon': both may run to step 30 (the base run reached step 20; at cp20 both get 10 steps and restart_full is restart). 'Non-final': the equal-horizon points before the last decision point (20 steps each). 'restart_full longer': restart_full had more steps (mean extra steps in the next column). Last column: the budget effect at a fixed start, restart_full - restart (both from the original files; restart_full with more than 10 steps).

| State | equal horizon | of which non-final | restart_full longer | extra steps | restart_full - restart |
|---|---|---|---|---:|---|
| done | +0.500 [+0.500, +0.500] (n 2, 2/0/0) | +0.333 [+0.333, +0.333] (n 1, 1/0/0) | +0.000 [+0.000, +0.000] (n 6, 0/6/0) | 3.7 | -0.048 [-0.200, +0.000] (n 7, 0/6/1) |
| partial | - | - | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | 12.0 | +0.000 [+0.000, +0.000] (n 1, 0/1/0) |
| not_done | - | - | +0.000 [+0.000, +0.000] (n 1, 0/1/0) | 12.0 | +0.000 [+0.000, +0.000] (n 1, 0/1/0) |
| all | +0.500 [+0.500, +0.500] (n 2, 2/0/0) | +0.333 [+0.333, +0.333] (n 1, 1/0/0) | +0.000 [+0.000, +0.000] (n 7, 0/7/0) | 4.9 | -0.042 [-0.167, +0.000] (n 8, 0/7/1) |

### pooled

| State | Points | continue | reset_context | rollback | restart | stop | continue_to_end | restart_full | order holds / flat |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| done | 88 | 1.00 (88) | 0.98 (88) | 0.96 (45) | 0.62 (88) | 1.00 (88) | 1.00 (88) | 0.71 (88) | 87/88, 36 flat |
| partial | 25 | 0.31 (25) | 0.19 (25) | 0.12 (14) | 0.05 (25) | 0.00 (25) | 0.31 (25) | 0.19 (25) | 21/25, 15 flat |
| none | 40 | 0.21 (40) | 0.16 (40) | 0.06 (11) | 0.06 (40) | 0.00 (40) | 0.33 (40) | 0.25 (40) | 36/40, 25 flat |
| broken | 6 | 0.33 (6) | 0.17 (6) | 0.11 (3) | 0.00 (6) | 0.00 (6) | 0.33 (6) | 0.11 (6) | 6/6, 4 flat |
| not_done | 71 | 0.25 (71) | 0.17 (71) | 0.10 (28) | 0.05 (71) | 0.00 (71) | 0.32 (71) | 0.22 (71) | 63/71, 44 flat |
| all | 159 | 0.67 (159) | 0.62 (159) | 0.63 (73) | 0.36 (159) | 0.55 (159) | 0.70 (159) | 0.49 (159) | 150/159, 80 flat |

(continue_to_end and restart_full means here mix budgets; use the paired comparisons below.)

10-step branches (equal budget):

| State | continue - reset_context | reset_context - rollback | rollback - restart | continue - rollback | continue - restart |
|---|---|---|---|---|---|
| done | +0.015 [+0.000, +0.034] (n 88, 3/85/0) | +0.030 [+0.000, +0.087] (n 45, 2/43/0) | +0.444 [+0.326, +0.553] (n 45, 31/14/0) | +0.037 [+0.000, +0.098] (n 45, 3/42/0) | +0.383 [+0.282, +0.491] (n 88, 51/37/0) |
| partial | +0.120 [-0.028, +0.288] (n 25, 6/17/2) | +0.000 [-0.133, +0.125] (n 14, 1/11/2) | +0.119 [+0.000, +0.308] (n 14, 3/11/0) | +0.214 [+0.000, +0.429] (n 14, 4/10/0) | +0.253 [+0.032, +0.507] (n 25, 8/16/1) |
| none | +0.050 [+0.000, +0.108] (n 40, 7/31/2) | -0.030 [-0.091, +0.000] (n 11, 0/10/1) | -0.030 [-0.182, +0.091] (n 11, 1/9/1) | -0.061 [-0.152, +0.000] (n 11, 0/9/2) | +0.150 [+0.036, +0.283] (n 40, 12/26/2) |
| broken | +0.167 [+0.000, +0.500] (n 6, 1/5/0) | +0.222 [+0.000, +0.667] (n 3, 1/2/0) | +0.111 [+0.000, +0.333] (n 3, 1/2/0) | +0.222 [+0.000, +0.667] (n 3, 1/2/0) | +0.333 [+0.000, +1.000] (n 6, 2/4/0) |
| not_done | +0.085 [+0.019, +0.150] (n 71, 14/53/4) | +0.012 [-0.067, +0.099] (n 28, 2/23/3) | +0.060 [-0.044, +0.167] (n 28, 5/22/1) | +0.107 [-0.012, +0.229] (n 28, 5/21/2) | +0.202 [+0.088, +0.320] (n 71, 22/46/3) |
| all | +0.046 [+0.013, +0.082] (n 159, 17/138/4) | +0.023 [-0.022, +0.081] (n 73, 4/66/3) | +0.297 [+0.204, +0.390] (n 73, 36/36/1) | +0.064 [+0.005, +0.131] (n 73, 8/63/2) | +0.302 [+0.214, +0.385] (n 159, 73/83/3) |

Rest of the run, continue_to_end - restart_full. 'Equal horizon': both may run to step 30 (the base run reached step 20; at cp20 both get 10 steps and restart_full is restart). 'Non-final': the equal-horizon points before the last decision point (20 steps each). 'restart_full longer': restart_full had more steps (mean extra steps in the next column). Last column: the budget effect at a fixed start, restart_full - restart (both from the original files; restart_full with more than 10 steps).

| State | equal horizon | of which non-final | restart_full longer | extra steps | restart_full - restart |
|---|---|---|---|---:|---|
| done | +0.583 [+0.472, +0.719] (n 24, 19/5/0) | +0.167 [+0.042, +0.333] (n 8, 3/5/0) | +0.182 [+0.091, +0.281] (n 64, 23/41/0) | 6.0 | +0.111 [+0.029, +0.197] (n 72, 22/42/8) |
| partial | +0.394 [+0.083, +0.758] (n 11, 5/6/0) | +0.111 [+0.000, +0.333] (n 3, 1/2/0) | -0.095 [-0.333, +0.051] (n 14, 1/11/2) | 6.2 | +0.196 [+0.067, +0.356] (n 17, 5/12/0) |
| none | +0.275 [+0.078, +0.510] (n 17, 7/9/1) | +0.311 [+0.089, +0.556] (n 15, 7/7/1) | -0.058 [-0.188, +0.050] (n 23, 2/17/4) | 5.9 | +0.202 [+0.074, +0.333] (n 38, 14/23/1) |
| broken | +0.667 [+0.667, +0.667] (n 2, 2/0/0) | +0.333 [+0.333, +0.333] (n 1, 1/0/0) | +0.000 [+0.000, +0.000] (n 4, 0/4/0) | 3.5 | +0.133 [+0.000, +0.667] (n 5, 1/4/0) |
| not_done | +0.344 [+0.106, +0.570] (n 30, 14/15/1) | +0.281 [+0.078, +0.467] (n 19, 9/9/1) | -0.065 [-0.167, +0.022] (n 41, 3/32/6) | 5.8 | +0.194 [+0.103, +0.292] (n 60, 20/39/1) |
| all | +0.451 [+0.317, +0.583] (n 54, 33/20/1) | +0.247 [+0.101, +0.389] (n 27, 12/14/1) | +0.086 [+0.013, +0.160] (n 105, 26/73/6) | 5.9 | +0.149 [+0.079, +0.227] (n 132, 42/81/9) |

### Where the ordering fails

Every dataset x state cell (states done/partial/none/broken/not_done; pooled included) where the action that keeps less state has the higher mean. 'Excludes 0' = the 95% interval is entirely below 0 and rests on at least 3 tasks (with fewer, the task bootstrap is degenerate).

| Dataset | State | Comparison (a - b) | Budget | n | Tasks | diff [95%] | Excludes 0 |
|---|---|---|---|---:|---:|---|---|
| nov25-dev | partial | continue-reset_context | 10-step | 4 | 2 | -0.083 [-0.167, +0.000] | n/a, < 3 tasks |
| nov25-dev | partial | continue_to_end-restart_full | rest of run, restart_full longer | 2 | 1 | -0.333 [-0.333, -0.333] | n/a, < 3 tasks |
| nov25-dev | not_done | continue-reset_context | 10-step | 12 | 7 | -0.028 [-0.121, +0.067] | no |
| nov25-dev | not_done | continue_to_end-restart_full | rest of run, restart_full longer | 6 | 3 | -0.111 [-0.333, +0.000] | no |
| nov25-heldout | none | continue-rollback | 10-step | 6 | 6 | -0.056 [-0.167, +0.000] | no |
| nov25-heldout | none | continue_to_end-restart_full | rest of run, restart_full longer | 12 | 6 | -0.139 [-0.361, +0.000] | no |
| nov25-heldout | not_done | continue-rollback | 10-step | 8 | 8 | -0.042 [-0.125, +0.000] | no |
| nov25-heldout | not_done | continue_to_end-restart_full | rest of run, restart_full longer | 16 | 8 | -0.104 [-0.271, +0.000] | no |
| swepro-hard | partial | reset_context-rollback | 10-step | 6 | 6 | -0.056 [-0.167, +0.000] | no |
| swepro-hard | partial | continue_to_end-restart_full | rest of run, restart_full longer | 6 | 4 | -0.111 [-0.600, +0.200] | no |
| swepro-hard | none | reset_context-rollback | 10-step | 3 | 3 | -0.111 [-0.333, +0.000] | no |
| swepro-hard | none | rollback-restart | 10-step | 3 | 3 | -0.222 [-0.667, +0.000] | no |
| swepro-hard | none | continue-rollback | 10-step | 3 | 3 | -0.111 [-0.333, +0.000] | no |
| swepro-hard | not_done | continue_to_end-restart_full | rest of run, restart_full longer | 14 | 9 | -0.048 [-0.273, +0.118] | no |
| pooled | partial | continue_to_end-restart_full | rest of run, restart_full longer | 14 | 8 | -0.095 [-0.333, +0.051] | no |
| pooled | none | reset_context-rollback | 10-step | 11 | 11 | -0.030 [-0.091, +0.000] | no |
| pooled | none | rollback-restart | 10-step | 11 | 11 | -0.030 [-0.182, +0.091] | no |
| pooled | none | continue-rollback | 10-step | 11 | 11 | -0.061 [-0.152, +0.000] | no |
| pooled | none | continue_to_end-restart_full | rest of run, restart_full longer | 23 | 14 | -0.058 [-0.188, +0.050] | no |
| pooled | not_done | continue_to_end-restart_full | rest of run, restart_full longer | 41 | 23 | -0.065 [-0.167, +0.022] | no |

20 cells violate the ordering, 11 of them at 10 steps and 0 at equal horizon; 0 have an interval excluding 0 on at least 3 tasks.

### The 'none' state on swepro-hard2 (the old heatmap's exception)

The old figure compared the 10-step continue branch with restart_full, which had 20 steps at these points.

| Task | Point | 10-step continue | continue_to_end (steps) | restart_full (steps) |
|---|---|---:|---:|---:|
| flipt-2ca5dfb3 | cp10 | 0.33 | 1.00 (20) | 0.67 (20) |
| navidrome-874b17b8 | cp10 | 1.00 | 1.00 (20) | 1.00 (20) |
| openlibrary-322d7a46 | cp10 | 1.00 | 1.00 (20) | 1.00 (20) |
| openlibrary-53d376b1 | cp10 | 0.00 | 0.00 (20) | 0.33 (20) |
| openlibrary-b67138b3 | cp10 | 0.00 | 1.00 (20) | 0.00 (20) |
| vuls-e1fab805 | cp10 | 0.33 | 1.00 (20) | 0.33 (20) |
| webclients-c5a2089c | cp10 | 1.00 | 1.00 (15) | 0.67 (20) |

Means over 7 points: 10-step continue 0.524, continue_to_end 0.857, restart_full 0.571. Equal-horizon points: 6 (continue_to_end 0.833, restart_full 0.556).

## 2. Harm from a solved state

Decision points whose current files already pass the held-out tests ('done'). For each arm: branch outcomes that end unsolved. For restart and restart_full this is a failure to re-solve from the original files, not damage to the solution. Upper bounds are exact (Clopper-Pearson) one-sided 95%. Samples from the same point share a start, so the per-point bound (any of its repeats unsolved) is the conservative one. continue_to_end (always-continue from the point to the end of the run) is counted once per base run, from its first done point, because a run's done points share the same last-point repeats; its 'points' are base runs.

| Dataset | Arm | Steps | Unsolved / samples | rate | 95% upper | Points with any unsolved / points | 95% upper | Tasks affected |
|---|---|---|---:|---:|---:|---:|---:|---:|
| nov25-dev | continue | 10 | 0 / 90 | 0.000 | 0.033 | 0 / 30 | 0.095 | 0 / 19 |
| nov25-dev | continue_to_end | 10-20 | 0 / 57 | 0.000 | 0.051 | 0 / 19 | 0.146 | 0 / 19 |
| nov25-dev | reset_context | 10 | 1 / 90 | 0.011 | 0.052 | 1 / 30 | 0.149 | 1 / 19 |
| nov25-dev | rollback | 10 | 2 / 39 | 0.051 | 0.153 | 2 / 13 | 0.410 | 2 / 13 |
| nov25-dev | restart | 10 | 35 / 90 | 0.389 | 0.481 | 18 / 30 | 0.750 | 11 / 19 |
| nov25-dev | restart_full | 10-24 | 21 / 90 | 0.233 | 0.318 | 11 / 30 | 0.533 | 8 / 19 |
| nov25-heldout | continue | 10 | 0 / 3 | 0.000 | 0.632 | 0 / 1 | 0.950 | 0 / 1 |
| nov25-heldout | continue_to_end | 10 | 0 / 3 | 0.000 | 0.632 | 0 / 1 | 0.950 | 0 / 1 |
| nov25-heldout | reset_context | 10 | 0 / 3 | 0.000 | 0.632 | 0 / 1 | 0.950 | 0 / 1 |
| nov25-heldout | restart | 10 | 0 / 3 | 0.000 | 0.632 | 0 / 1 | 0.950 | 0 / 1 |
| nov25-heldout | restart_full | 21 | 0 / 3 | 0.000 | 0.632 | 0 / 1 | 0.950 | 0 / 1 |
| swepro-hard | continue | 10 | 0 / 57 | 0.000 | 0.051 | 0 / 19 | 0.146 | 0 / 11 |
| swepro-hard | continue_to_end | 10-20 | 0 / 33 | 0.000 | 0.087 | 0 / 11 | 0.238 | 0 / 11 |
| swepro-hard | reset_context | 10 | 1 / 57 | 0.018 | 0.081 | 1 / 19 | 0.226 | 1 / 11 |
| swepro-hard | rollback | 10 | 0 / 33 | 0.000 | 0.087 | 0 / 11 | 0.238 | 0 / 11 |
| swepro-hard | restart | 10 | 28 / 57 | 0.491 | 0.607 | 14 / 19 | 0.890 | 9 / 11 |
| swepro-hard | restart_full | 10-20 | 24 / 57 | 0.421 | 0.539 | 12 / 19 | 0.812 | 9 / 11 |
| swepro-hard2 | continue | 10 | 0 / 90 | 0.000 | 0.033 | 0 / 30 | 0.095 | 0 / 19 |
| swepro-hard2 | continue_to_end | 10-20 | 0 / 57 | 0.000 | 0.051 | 0 / 19 | 0.146 | 0 / 19 |
| swepro-hard2 | reset_context | 10 | 2 / 90 | 0.022 | 0.068 | 1 / 30 | 0.149 | 1 / 19 |
| swepro-hard2 | rollback | 10 | 3 / 51 | 0.059 | 0.145 | 1 / 17 | 0.250 | 1 / 17 |
| swepro-hard2 | restart | 10 | 36 / 90 | 0.400 | 0.492 | 18 / 30 | 0.750 | 13 / 19 |
| swepro-hard2 | restart_full | 10-23 | 29 / 90 | 0.322 | 0.412 | 17 / 30 | 0.721 | 12 / 19 |
| swepro-heldout | continue | 10 | 0 / 24 | 0.000 | 0.117 | 0 / 8 | 0.312 | 0 / 4 |
| swepro-heldout | continue_to_end | 11,19,20 | 0 / 12 | 0.000 | 0.221 | 0 / 4 | 0.527 | 0 / 4 |
| swepro-heldout | reset_context | 10 | 0 / 24 | 0.000 | 0.117 | 0 / 8 | 0.312 | 0 / 4 |
| swepro-heldout | rollback | 10 | 0 / 12 | 0.000 | 0.221 | 0 / 4 | 0.527 | 0 / 4 |
| swepro-heldout | restart | 10 | 2 / 24 | 0.083 | 0.240 | 1 / 8 | 0.471 | 1 / 4 |
| swepro-heldout | restart_full | 10-20 | 3 / 24 | 0.125 | 0.292 | 2 / 8 | 0.600 | 1 / 4 |
| pooled | continue | 10 | 0 / 264 | 0.000 | 0.011 | 0 / 88 | 0.033 | 0 / 43 |
| pooled | continue_to_end | 10-20 | 0 / 162 | 0.000 | 0.018 | 0 / 54 | 0.054 | 0 / 43 |
| pooled | reset_context | 10 | 4 / 264 | 0.015 | 0.034 | 3 / 88 | 0.086 | 3 / 43 |
| pooled | rollback | 10 | 5 / 135 | 0.037 | 0.076 | 3 / 45 | 0.163 | 3 / 35 |
| pooled | restart | 10 | 101 / 264 | 0.383 | 0.434 | 51 / 88 | 0.669 | 26 / 43 |
| pooled | restart_full | 10-24 | 77 / 264 | 0.292 | 0.341 | 42 / 88 | 0.570 | 24 / 43 |

## 3. Environment natural experiment: SWE-bench Pro 4k vs. 32k

The same 24 tasks, collected twice. Per task: always-continue (AC), in-sample oracle (Ois) and cross-fit oracle (Ocf, as in results/headroom). Differences are 32k - 4k, paired over tasks; 'up/same/down' count tasks; p is the exact two-sided sign test.

| Quantity | 4k | 32k | 32k - 4k [95%] | tasks up / same / down | sign p |
|---|---:|---:|---|---|---:|
| always-continue | 0.597 | 0.917 | +0.319 [+0.139, +0.500] | 9 / 15 / 0 | 0.0039 |
| in-sample oracle | 0.681 | 0.931 | +0.250 [+0.111, +0.417] | 9 / 15 / 0 | 0.0039 |
| cross-fit oracle | 0.625 | 0.889 | +0.264 [+0.097, +0.444] | 9 / 14 / 1 | 0.0215 |
| headroom Ois - AC | +0.083 [+0.000, +0.194] | +0.014 [+0.000, +0.042] | - | - | - |
| headroom Ocf - AC | +0.028 [-0.042, +0.125] | -0.028 [-0.069, +0.000] | - | - | - |
| change in Ois - AC | - | - | -0.069 [-0.181, +0.014] | 1 / 20 / 3 | 0.6250 |
| AC 32k - in-sample oracle 4k | - | - | +0.236 [+0.083, +0.403] | 8 / 16 / 0 | 0.0078 |
| AC 32k - cross-fit oracle 4k | - | - | +0.292 [+0.139, +0.458] | 10 / 14 / 0 | 0.0020 |
| all-fail decision points | 14/45 (0.311) | 4/46 (0.087) | - | - | - |
| all-fail tasks | 6 | 1 | - | all-fail only at 4k 5, only at 32k 0 | 0.0625 |

Always-continue by the 4k failure label (`policies.headroom.failure_labels`; environment = truncation or timeout):

| 4k label | Tasks | AC 4k | AC 32k |
|---|---:|---:|---:|
| no_failure | 13 | 1.000 | 1.000 |
| test_failure | 5 | 0.000 | 0.600 |
| timeout (environment) | 2 | 0.000 | 1.000 |
| truncation (environment) | 4 | 0.333 | 1.000 |

Per task:

| Task | 4k label | AC 4k | AC 32k | Ois 4k | Ois 32k | Ocf 4k | Ocf 32k | all-fail points 4k | 32k | 32k label |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| ansible-40ade1f8 | truncation | 0.00 | 1.00 | 0.00 | 1.00 | 0.00 | 1.00 | 1/1 | 0/2 | - |
| ansible-d33bedc4 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/2 | 0/2 | - |
| element-5dfde12c | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/2 | 0/2 | - |
| element-66d0b318 | timeout | 0.00 | 1.00 | 0.00 | 1.00 | 0.00 | 1.00 | 2/2 | 0/2 | - |
| flipt-2ca5dfb3 | truncation | 0.67 | 1.00 | 0.67 | 1.00 | 0.67 | 0.67 | 0/2 | 0/2 | - |
| flipt-c1728053 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/2 | 0/2 | - |
| navidrome-69e0a266 | test_failure | 0.00 | 1.00 | 0.33 | 1.00 | 0.00 | 1.00 | 1/2 | 0/2 | - |
| navidrome-874b17b8 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/2 | 0/2 | - |
| openlibrary-0dc5b20f | - | 1.00 | 1.00 | 1.00 | 1.00 | 0.67 | 1.00 | 0/2 | 0/2 | - |
| openlibrary-322d7a46 | test_failure | 0.00 | 1.00 | 0.00 | 1.00 | 0.00 | 1.00 | 2/2 | 0/2 | - |
| openlibrary-53d376b1 | test_failure | 0.00 | 0.00 | 0.00 | 0.33 | 0.00 | 0.00 | 2/2 | 1/2 | test_failure |
| openlibrary-6e889f4a | test_failure | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 2/2 | 2/2 | test_failure |
| openlibrary-b67138b3 | test_failure | 0.00 | 1.00 | 0.00 | 1.00 | 0.00 | 1.00 | 2/2 | 1/2 | - |
| qutebrowser-c09e1439 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/2 | 0/2 | - |
| qutebrowser-e70f5b03 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/2 | 0/2 | - |
| teleport-1316e672 | truncation | 0.00 | 1.00 | 0.67 | 1.00 | 0.67 | 1.00 | 1/2 | 0/2 | - |
| teleport-65438e6e | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/2 | 0/2 | - |
| teleport-7744f72c | truncation | 0.67 | 1.00 | 0.67 | 1.00 | 0.33 | 1.00 | 0/1 | 0/2 | - |
| teleport-f432a71a | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/2 | 0/1 | - |
| tutanota-f373ac38 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1/2 | 0/2 | - |
| vuls-5af1a227 | timeout | 0.00 | 1.00 | 1.00 | 1.00 | 0.67 | 1.00 | 0/1 | 0/1 | - |
| vuls-e1fab805 | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.67 | 0/2 | 0/2 | - |
| webclients-5f0745dd | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/2 | 0/2 | - |
| webclients-c5a2089c | - | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0/2 | 0/2 | - |

What else changed between the batches (from the run manifests):

- max_output_tokens: swepro-hard 4096; swepro-hard2 32768
- cpus: swepro-hard 2.0; swepro-hard2 6.0
- code_commit: swepro-hard 2bf3204; swepro-hard2 e9e539a
- model: swepro-hard anthropic/claude-haiku-5-5; swepro-hard2 anthropic/claude-haiku-5-5
- temperature: swepro-hard 1.0; swepro-hard2 1.0
- Each batch has its own base runs (temperature 1), so the decision points and their states differ; the comparison is per task, not per decision point.
- The output cap and the CPU count changed together, so their effects cannot be separated. `harness/config/pilot.toml` records that cold builds took 185-202 s at 2 CPUs, over the 120 s command limit.

## 4. Regime: P(stuck) x rescue rate

Per task: failure mass F = 1 - AC (P(stuck) under always-continue). Recovery gain G = cross-fit value of the best plan among {always-continue} and {a recovery action (reset_context, rollback, restart, restart_full) at any decision point}, minus AC; choose on 2 repeats, score on the third, ties to always-continue. Stop is excluded (its gain is shown separately). Rescue rate r = sum G / sum F (95% interval: tasks resampled, ratio of sums).

By construction: (i) G = 0 on every task with AC = 1 (no plan beats 3/3 on the two selection repeats, and ties go to continue), so all gain comes from stuck tasks and G <= F; (ii) dataset G = F x r is an identity, so F and G share a term and their correlation across datasets is partly forced. The informative quantity is r.

| Dataset | Tasks | F = 1 - AC | stuck tasks (AC < 1) | AC = 0 | all-fail tasks | G cross-fit [95%] | G in-sample | stop gain cross-fit | r [95%] | r in-sample | F x pooled r (upper) |
|---|---:|---:|---:|---:|---:|---|---:|---:|---|---:|---|
| nov25-dev | 24 | 0.208 | 5 | 5 | 4 | +0.014 [+0.000, +0.042] | +0.028 | +0.000 | 0.067 [+0.000, +0.222] | 0.133 | 0.019 (0.044) |
| nov25-heldout | 9 | 0.889 | 8 | 8 | 6 | +0.111 [+0.000, +0.333] | +0.148 | +0.000 | 0.125 [+0.000, +0.375] | 0.167 | 0.081 (0.186) |
| swepro-hard | 24 | 0.403 | 11 | 9 | 6 | +0.042 [-0.028, +0.139] | +0.083 | +0.000 | 0.103 [-0.077, +0.308] | 0.207 | 0.037 (0.084) |
| swepro-hard2 | 24 | 0.083 | 2 | 2 | 1 | +0.000 [+0.000, +0.000] | +0.014 | +0.000 | 0.000 [+0.000, +0.000] | 0.167 | 0.008 (0.017) |
| swepro-heldout | 5 | 0.200 | 1 | 1 | 1 | +0.000 [+0.000, +0.000] | +0.000 | +0.000 | 0.000 [+0.000, +0.000] | 0.000 | 0.018 (0.042) |

Pooled over the 86 task-datasets (62 distinct tasks; the 24 SWE-bench Pro dev tasks appear in both batches and are resampled together): rescue rate 0.091 [+0.000, +0.209]. Of 27 stuck task-datasets, 4 have a positive cross-fit recovery gain and 1 a negative one.

Positive: nov25-dev:databricks__dbt-databricks-1428, nov25-heldout:schemathesis__schemathesis-3933, swepro-hard:teleport-1316e672, swepro-hard:vuls-5af1a227. Negative: swepro-hard:teleport-7744f72c.

Which actions carry the cross-fit gain (sum over task-datasets of each fold's (picked plan - AC on the held-out repeat) / 3, by the picked action; 'rescued folds' = folds where the pick succeeded and AC failed):

| Action | Gain sum | Rescued folds |
|---|---:|---:|
| reset_context | +0.000 | 0 |
| rollback | +0.000 | 0 |
| restart | +0.667 | 2 |
| restart_full | +1.667 | 6 |

Across the 5 datasets, Spearman rho(F, G) = 0.97, exact one-sided permutation p = 0.017 (120 permutations). This is partly forced by (i) and (ii) above and rests on 5 points; do not read it as evidence that recovery works better where agents fail more.

Stuck tasks per dataset (AC < 1): best recovery plan in-sample and cross-fit gain.

| Dataset | Task | AC | best recovery plan (in-sample) | its value | G cross-fit | cross-fit picks |
|---|---|---:|---|---:|---:|---|
| nov25-dev | databricks__dbt-databricks-1428 | 0.00 | restart_full@cp10 | 0.67 | +0.333 | reset_context@cp10, restart_full@cp10, restart_full@cp10 |
| nov25-dev | graphistry__pygraphistry-1277 | 0.00 | restart@cp10 | 0.00 | +0.000 | continue@cp20, continue@cp20, continue@cp20 |
| nov25-dev | nesquena__hermes-webui-2056 | 0.00 | reset_context@cp10 | 0.00 | +0.000 | continue@early-submit@12, continue@early-submit@12, continue@early-submit@12 |
| nov25-dev | pallets__click-3239 | 0.00 | reset_context@early-submit@15 | 0.00 | +0.000 | continue@early-submit@15, continue@early-submit@15, continue@early-submit@15 |
| nov25-dev | python-wheel-build__fromager-1124 | 0.00 | reset_context@cp10 | 0.00 | +0.000 | continue@cp20, continue@cp20, continue@cp20 |
| nov25-heldout | copier-org__copier-2646 | 0.00 | reset_context@cp10 | 0.00 | +0.000 | continue@early-submit@18, continue@early-submit@18, continue@early-submit@18 |
| nov25-heldout | deepset-ai__haystack-10547 | 0.00 | rollback@early-submit@12 | 0.00 | +0.000 | continue@early-submit@12, continue@early-submit@12, continue@early-submit@12 |
| nov25-heldout | harumiweb__exstruct-113 | 0.00 | rollback@early-submit@11 | 0.00 | +0.000 | continue@early-submit@11, continue@early-submit@11, continue@early-submit@11 |
| nov25-heldout | nesquena__hermes-webui-1818 | 0.00 | reset_context@cp10 | 0.00 | +0.000 | continue@early-submit@17, continue@early-submit@17, continue@early-submit@17 |
| nov25-heldout | pennylaneai__pennylane-9298 | 0.00 | reset_context@cp10 | 0.00 | +0.000 | continue@early-submit@16, continue@early-submit@16, continue@early-submit@16 |
| nov25-heldout | schemathesis__schemathesis-3933 | 0.00 | restart_full@cp10 | 1.00 | +1.000 | restart_full@cp10, restart_full@cp10, restart_full@cp10 |
| nov25-heldout | strands-agents__sdk-python-1719 | 0.00 | restart@cp10 | 0.00 | +0.000 | continue@early-submit@18, continue@early-submit@18, continue@early-submit@18 |
| nov25-heldout | tobymao__sqlglot-7187 | 0.00 | restart_full@cp10 | 0.33 | +0.000 | continue@early-submit@16, restart_full@cp10, restart_full@cp10 |
| swepro-hard | ansible-40ade1f8 | 0.00 | restart_full@early-exit@6 | 0.00 | +0.000 | continue@early-exit@6, continue@early-exit@6, continue@early-exit@6 |
| swepro-hard | element-66d0b318 | 0.00 | reset_context@early-submit@18 | 0.00 | +0.000 | continue@early-submit@18, continue@early-submit@18, continue@early-submit@18 |
| swepro-hard | flipt-2ca5dfb3 | 0.67 | restart_full@cp10 | 0.33 | +0.000 | continue@early-exit@14, continue@early-exit@14, continue@early-exit@14 |
| swepro-hard | navidrome-69e0a266 | 0.00 | rollback@early-submit@17 | 0.33 | +0.000 | rollback@early-submit@17, restart_full@early-submit@17, rollback@early-submit@17 |
| swepro-hard | openlibrary-322d7a46 | 0.00 | restart@cp10 | 0.00 | +0.000 | continue@cp20, continue@cp20, continue@cp20 |
| swepro-hard | openlibrary-53d376b1 | 0.00 | reset_context@cp10 | 0.00 | +0.000 | continue@cp20, continue@cp20, continue@cp20 |
| swepro-hard | openlibrary-6e889f4a | 0.00 | rollback@early-submit@11 | 0.00 | +0.000 | continue@early-submit@11, continue@early-submit@11, continue@early-submit@11 |
| swepro-hard | openlibrary-b67138b3 | 0.00 | restart@cp10 | 0.00 | +0.000 | continue@cp20, continue@cp20, continue@cp20 |
| swepro-hard | teleport-1316e672 | 0.00 | restart@early-exit@13 | 0.67 | +0.667 | restart@early-exit@13, restart@early-exit@13, restart@early-exit@13 |
| swepro-hard | teleport-7744f72c | 0.67 | reset_context@early-exit@8 | 0.67 | -0.333 | continue@early-exit@8, continue@early-exit@8, restart_full@early-exit@8 |
| swepro-hard | vuls-5af1a227 | 0.00 | restart_full@cp10 | 1.00 | +0.667 | restart_full@cp10, restart_full@cp10, reset_context@cp10 |
| swepro-hard2 | openlibrary-53d376b1 | 0.00 | restart_full@cp10 | 0.33 | +0.000 | restart_full@cp10, continue@cp20, restart_full@cp10 |
| swepro-hard2 | openlibrary-6e889f4a | 0.00 | rollback@early-submit@12 | 0.00 | +0.000 | continue@early-submit@12, continue@early-submit@12, continue@early-submit@12 |
| swepro-heldout | openlibrary-7cbfb812 | 0.00 | reset_context@early-submit@8 | 0.00 | +0.000 | continue@early-submit@8, continue@early-submit@8, continue@early-submit@8 |

## Caveats printed by the script

- Progress states are read from the held-out tests at the decision point (the `stop` outcome), so they describe the point; a controller could not observe them.
- Points on the same base run share its last-point continue repeats, so `continue_to_end` values of a task's first and last point are not independent. Intervals resample tasks, which keeps such points together.
- At non-final points, continue's 10-step value mixes one base-segment repeat with two branch repeats; all three were given 10 steps from the same state.
- rollback exists only at non-first points (at the first point it is restart), so rollback cells rest on fewer points, mostly cp20 and early submits of runs that reached step 10.
- Small cells: every state x dataset cell with n < 10 is a hint, not evidence.
- nov25-dev: 12 of 42 decision points have equal horizons for continue_to_end and restart_full (6 of 24 base runs reach step 20).
- nov25-heldout: 0 of 17 decision points have equal horizons for continue_to_end and restart_full (0 of 9 base runs reach step 20).
- swepro-hard: 22 of 45 decision points have equal horizons for continue_to_end and restart_full (11 of 24 base runs reach step 20).
- swepro-hard2: 18 of 46 decision points have equal horizons for continue_to_end and restart_full (9 of 24 base runs reach step 20).
- swepro-heldout: 2 of 9 decision points have equal horizons for continue_to_end and restart_full (1 of 5 base runs reach step 20).
