# Cost-success frontier, termination lag and a simple stopper

AI-generated report (Claude), written by `python -m policies.cost_frontier` from committed run data only. No model calls. Numbers only come from `results.json`; the script checks that its always-continue, oracle, POMDP and progress-POMDP numbers reproduce `results/progress/*/results.json` at lambda 0, 1, 3, 10.

## Units of lambda

Reward per task = held-out success (0 to 1, the mean over a branch's repeats) - lambda x cost in USD per task. So lambda is in success per dollar: one unit of lambda makes $1 of spend per task as costly as one whole solved task. A policy at lambda prefers a more expensive option only if it buys more than lambda x (extra $) of success, i.e. it pays at most $1/lambda per additional expected solve (lambda 1: $1; lambda 10: $0.10; lambda 100: $0.01).

| dataset | tasks | always-continue $/task | lambda x that cost at lambda 1 / 10 / 100 | oracle: first / last lambda where its choice changes |
|---|---:|---:|---|---|
| nov25-dev | 24 | 0.0118 | 0.012 / 0.118 / 1.18 | 42.2 / 196 |
| nov25-heldout | 9 | 0.0120 | 0.012 / 0.120 / 1.20 | 24.7 / 85.3 |
| swepro-hard | 24 | 0.0194 | 0.019 / 0.194 / 1.94 | 33.6 / 330 |
| swepro-hard2 | 24 | 0.0275 | 0.028 / 0.275 / 2.75 | 7.76 / 254 |
| swepro-heldout | 5 | 0.0147 | 0.015 / 0.147 / 1.47 | never |

## 1. Frontier (success vs. $ per task)

Baselines as `policies.baselines` defines them; `fixed-X` takes X at the first decision point (`fixed-stop` = always stop at the first decision point). POMDP and progress POMDP are evaluated as in `policies/pomdp.py` / `policies/progress.py`: leave-one-task-out on the dev sets, fitted on the dev set and played on the held-out sets. The oracle uses held-out results (an upper bound, not a policy); its frontier is traced at every lambda where any task's choice changes.

### nov25-dev: SWE-rebench dev (Nov 25)

Runs `runs/stage2-issues/stage2-issues-*`. 24 tasks. Figure: `fig_nov25-dev.png`.

| policy | success | $ / task |
|---|---:|---:|
| always-continue | 0.792 | 0.0118 |
| stop-on-submit-and-visible-pass | 0.792 | 0.0108 |
| reference:stop-on-visible-pass-naive | 0.750 | 0.0071 |
| restart-after-1-failures | 0.708 | 0.0117 |
| restart-after-2-failures | 0.736 | 0.0120 |
| fixed-reset_context | 0.778 | 0.0095 |
| fixed-rollback | 0.500 | 0.0117 |
| fixed-restart | 0.500 | 0.0117 |
| fixed-stop | 0.708 | 0.0060 |
| fixed-restart_full | 0.681 | 0.0153 |
| reset-at-last | 0.778 | 0.0117 |
| accept-submit | 0.792 | 0.0108 |
| pomdp-exact (LOTO, lambda 0) | 0.778 | 0.0116 |
| pomdp-exact (LOTO, lambda 1) | 0.778 | 0.0116 |
| pomdp-exact (LOTO, lambda 3) | 0.778 | 0.0118 |
| pomdp-exact (LOTO, lambda 10) | 0.764 | 0.0103 |
| pomdp-exact (LOTO, lambda 30) | 0.708 | 0.0075 |
| pomdp-exact (LOTO, lambda 100) | 0.708 | 0.0060 |
| pomdp-exact (LOTO, lambda 300) | 0.708 | 0.0060 |
| pomdp-exact (LOTO, lambda 1000) | 0.708 | 0.0060 |
| progress-exact (LOTO, lambda 0) | 0.778 | 0.0110 |
| progress-exact (LOTO, lambda 1) | 0.778 | 0.0110 |
| progress-exact (LOTO, lambda 3) | 0.778 | 0.0110 |
| progress-exact (LOTO, lambda 10) | 0.750 | 0.0105 |
| progress-exact (LOTO, lambda 30) | 0.736 | 0.0072 |
| progress-exact (LOTO, lambda 100) | 0.708 | 0.0060 |
| progress-exact (LOTO, lambda 300) | 0.708 | 0.0060 |
| progress-exact (LOTO, lambda 1000) | 0.708 | 0.0060 |
| pomdp-qmdp (LOTO, lambda 0) | 0.778 | 0.0116 |
| pomdp-qmdp (LOTO, lambda 1) | 0.778 | 0.0116 |
| pomdp-qmdp (LOTO, lambda 3) | 0.778 | 0.0118 |
| pomdp-qmdp (LOTO, lambda 10) | 0.778 | 0.0107 |
| pomdp-qmdp (LOTO, lambda 30) | 0.708 | 0.0086 |
| pomdp-qmdp (LOTO, lambda 100) | 0.708 | 0.0060 |
| pomdp-qmdp (LOTO, lambda 300) | 0.708 | 0.0060 |
| pomdp-qmdp (LOTO, lambda 1000) | 0.708 | 0.0060 |
| progress-qmdp (LOTO, lambda 0) | 0.778 | 0.0110 |
| progress-qmdp (LOTO, lambda 1) | 0.778 | 0.0110 |
| progress-qmdp (LOTO, lambda 3) | 0.778 | 0.0110 |
| progress-qmdp (LOTO, lambda 10) | 0.750 | 0.0105 |
| progress-qmdp (LOTO, lambda 30) | 0.736 | 0.0072 |
| progress-qmdp (LOTO, lambda 100) | 0.708 | 0.0060 |
| progress-qmdp (LOTO, lambda 300) | 0.708 | 0.0060 |
| progress-qmdp (LOTO, lambda 1000) | 0.708 | 0.0060 |
| oracle, lambda 0 | 0.819 | 0.0071 |
| oracle, lambda 1 | 0.819 | 0.0071 |
| oracle, lambda 3 | 0.819 | 0.0071 |
| oracle, lambda 10 | 0.819 | 0.0071 |
| oracle, lambda 30 | 0.819 | 0.0071 |
| oracle, lambda 100 | 0.764 | 0.0063 |
| oracle, lambda 300 | 0.708 | 0.0060 |
| oracle, lambda 1000 | 0.708 | 0.0060 |
| simple stopper (leave-one-task-out) | 0.750 | 0.0097 |

Oracle frontier (5 distinct points; lambda = the sampled range giving each point): lambda 196-1.66e+04: 0.708 @ $0.0060; lambda 187-194: 0.722 @ $0.0060; lambda 91-187: 0.764 @ $0.0063; lambda 42.2-89.4: 0.806 @ $0.0067; lambda 0-41.6: 0.819 @ $0.0071

### nov25-heldout: SWE-rebench held-out (Nov 25), fitted on dev

Runs `runs/heldout-issues/heldout-issues-*`, fitted on `runs/stage2-issues/stage2-issues-*`. 9 tasks. Figure: `fig_nov25-heldout.png`.

| policy | success | $ / task |
|---|---:|---:|
| always-continue | 0.111 | 0.0120 |
| stop-on-submit-and-visible-pass | 0.111 | 0.0099 |
| reference:stop-on-visible-pass-naive | 0.111 | 0.0067 |
| restart-after-1-failures | 0.111 | 0.0121 |
| restart-after-2-failures | 0.111 | 0.0124 |
| fixed-reset_context | 0.111 | 0.0135 |
| fixed-rollback | 0.111 | 0.0120 |
| fixed-restart | 0.111 | 0.0120 |
| fixed-stop | 0.111 | 0.0061 |
| fixed-restart_full | 0.259 | 0.0162 |
| reset-at-last | 0.148 | 0.0166 |
| accept-submit | 0.111 | 0.0097 |
| pomdp-exact (dev-fit, lambda 0) | 0.111 | 0.0120 |
| pomdp-exact (dev-fit, lambda 1) | 0.111 | 0.0120 |
| pomdp-exact (dev-fit, lambda 3) | 0.148 | 0.0166 |
| pomdp-exact (dev-fit, lambda 10) | 0.111 | 0.0100 |
| pomdp-exact (dev-fit, lambda 30) | 0.111 | 0.0066 |
| pomdp-exact (dev-fit, lambda 100) | 0.111 | 0.0061 |
| pomdp-exact (dev-fit, lambda 300) | 0.111 | 0.0061 |
| pomdp-exact (dev-fit, lambda 1000) | 0.111 | 0.0061 |
| progress-exact (dev-fit, lambda 0) | 0.111 | 0.0136 |
| progress-exact (dev-fit, lambda 1) | 0.111 | 0.0136 |
| progress-exact (dev-fit, lambda 3) | 0.111 | 0.0136 |
| progress-exact (dev-fit, lambda 10) | 0.111 | 0.0136 |
| progress-exact (dev-fit, lambda 30) | 0.111 | 0.0066 |
| progress-exact (dev-fit, lambda 100) | 0.111 | 0.0061 |
| progress-exact (dev-fit, lambda 300) | 0.111 | 0.0061 |
| progress-exact (dev-fit, lambda 1000) | 0.111 | 0.0061 |
| pomdp-qmdp (dev-fit, lambda 0) | 0.111 | 0.0120 |
| pomdp-qmdp (dev-fit, lambda 1) | 0.111 | 0.0120 |
| pomdp-qmdp (dev-fit, lambda 3) | 0.148 | 0.0166 |
| pomdp-qmdp (dev-fit, lambda 10) | 0.111 | 0.0100 |
| pomdp-qmdp (dev-fit, lambda 30) | 0.111 | 0.0068 |
| pomdp-qmdp (dev-fit, lambda 100) | 0.111 | 0.0061 |
| pomdp-qmdp (dev-fit, lambda 300) | 0.111 | 0.0061 |
| pomdp-qmdp (dev-fit, lambda 1000) | 0.111 | 0.0061 |
| progress-qmdp (dev-fit, lambda 0) | 0.111 | 0.0136 |
| progress-qmdp (dev-fit, lambda 1) | 0.111 | 0.0136 |
| progress-qmdp (dev-fit, lambda 3) | 0.111 | 0.0136 |
| progress-qmdp (dev-fit, lambda 10) | 0.111 | 0.0136 |
| progress-qmdp (dev-fit, lambda 30) | 0.111 | 0.0065 |
| progress-qmdp (dev-fit, lambda 100) | 0.111 | 0.0061 |
| progress-qmdp (dev-fit, lambda 300) | 0.111 | 0.0061 |
| progress-qmdp (dev-fit, lambda 1000) | 0.111 | 0.0061 |
| oracle, lambda 0 | 0.259 | 0.0089 |
| oracle, lambda 1 | 0.259 | 0.0089 |
| oracle, lambda 3 | 0.259 | 0.0089 |
| oracle, lambda 10 | 0.259 | 0.0089 |
| oracle, lambda 30 | 0.222 | 0.0074 |
| oracle, lambda 100 | 0.111 | 0.0061 |
| oracle, lambda 300 | 0.111 | 0.0061 |
| oracle, lambda 1000 | 0.111 | 0.0061 |
| simple stopper (chosen on all of `runs/stage2-issues/stage2-issues-*`, played here) | 0.111 | 0.0097 |

Oracle frontier (3 distinct points; lambda = the sampled range giving each point): lambda 85.3-1.35e+03: 0.111 @ $0.0061; lambda 24.7-73.3: 0.222 @ $0.0074; lambda 0-23.4: 0.259 @ $0.0089

### swepro-hard: SWE-bench Pro, old batch (4k output, 2 CPUs)

Runs `runs/swepro-hard/*`. 24 tasks. Figure: `fig_swepro-hard.png`.

| policy | success | $ / task |
|---|---:|---:|
| always-continue | 0.597 | 0.0194 |
| stop-on-submit-and-visible-pass | 0.597 | 0.0187 |
| reference:stop-on-visible-pass-naive | 0.444 | 0.0128 |
| restart-after-1-failures | 0.375 | 0.0185 |
| restart-after-2-failures | 0.500 | 0.0202 |
| fixed-reset_context | 0.486 | 0.0148 |
| fixed-rollback | 0.264 | 0.0166 |
| fixed-restart | 0.264 | 0.0166 |
| fixed-stop | 0.333 | 0.0086 |
| fixed-restart_full | 0.444 | 0.0214 |
| reset-at-last | 0.556 | 0.0196 |
| accept-submit | 0.542 | 0.0170 |
| pomdp-exact (LOTO, lambda 0) | 0.597 | 0.0202 |
| pomdp-exact (LOTO, lambda 1) | 0.597 | 0.0202 |
| pomdp-exact (LOTO, lambda 3) | 0.597 | 0.0201 |
| pomdp-exact (LOTO, lambda 10) | 0.556 | 0.0180 |
| pomdp-exact (LOTO, lambda 30) | 0.361 | 0.0153 |
| pomdp-exact (LOTO, lambda 100) | 0.333 | 0.0086 |
| pomdp-exact (LOTO, lambda 300) | 0.333 | 0.0086 |
| pomdp-exact (LOTO, lambda 1000) | 0.333 | 0.0086 |
| progress-exact (LOTO, lambda 0) | 0.597 | 0.0195 |
| progress-exact (LOTO, lambda 1) | 0.597 | 0.0195 |
| progress-exact (LOTO, lambda 3) | 0.597 | 0.0194 |
| progress-exact (LOTO, lambda 10) | 0.597 | 0.0194 |
| progress-exact (LOTO, lambda 30) | 0.431 | 0.0138 |
| progress-exact (LOTO, lambda 100) | 0.333 | 0.0086 |
| progress-exact (LOTO, lambda 300) | 0.333 | 0.0086 |
| progress-exact (LOTO, lambda 1000) | 0.333 | 0.0086 |
| pomdp-qmdp (LOTO, lambda 0) | 0.597 | 0.0202 |
| pomdp-qmdp (LOTO, lambda 1) | 0.597 | 0.0202 |
| pomdp-qmdp (LOTO, lambda 3) | 0.597 | 0.0201 |
| pomdp-qmdp (LOTO, lambda 10) | 0.597 | 0.0187 |
| pomdp-qmdp (LOTO, lambda 30) | 0.528 | 0.0173 |
| pomdp-qmdp (LOTO, lambda 100) | 0.333 | 0.0086 |
| pomdp-qmdp (LOTO, lambda 300) | 0.333 | 0.0086 |
| pomdp-qmdp (LOTO, lambda 1000) | 0.333 | 0.0086 |
| progress-qmdp (LOTO, lambda 0) | 0.597 | 0.0195 |
| progress-qmdp (LOTO, lambda 1) | 0.597 | 0.0195 |
| progress-qmdp (LOTO, lambda 3) | 0.597 | 0.0194 |
| progress-qmdp (LOTO, lambda 10) | 0.597 | 0.0194 |
| progress-qmdp (LOTO, lambda 30) | 0.431 | 0.0141 |
| progress-qmdp (LOTO, lambda 100) | 0.333 | 0.0086 |
| progress-qmdp (LOTO, lambda 300) | 0.333 | 0.0086 |
| progress-qmdp (LOTO, lambda 1000) | 0.333 | 0.0086 |
| oracle, lambda 0 | 0.681 | 0.0136 |
| oracle, lambda 1 | 0.681 | 0.0136 |
| oracle, lambda 3 | 0.681 | 0.0136 |
| oracle, lambda 10 | 0.681 | 0.0136 |
| oracle, lambda 30 | 0.681 | 0.0136 |
| oracle, lambda 100 | 0.500 | 0.0096 |
| oracle, lambda 300 | 0.375 | 0.0088 |
| oracle, lambda 1000 | 0.333 | 0.0086 |
| simple stopper (leave-one-task-out) | 0.597 | 0.0185 |

Oracle frontier (12 distinct points; lambda = the sampled range giving each point): lambda 330-2.66e+04: 0.333 @ $0.0086; lambda 172-319: 0.375 @ $0.0088; lambda 140-172: 0.417 @ $0.0090; lambda 132-140: 0.444 @ $0.0092; lambda 129-132: 0.458 @ $0.0093; lambda 79.2-128: 0.500 @ $0.0096; lambda 51.9-79.1: 0.528 @ $0.0100; lambda 50.1-51: 0.542 @ $0.0103; lambda 44.9-50.1: 0.583 @ $0.0111; lambda 36.3-44.9: 0.625 @ $0.0120; lambda 33.6-35.1: 0.653 @ $0.0128; lambda 0-32.9: 0.681 @ $0.0136

### swepro-hard2: SWE-bench Pro, new batch (32k output, 6 CPUs)

Runs `runs/swepro-hard2/*`. 24 tasks. Figure: `fig_swepro-hard2.png`.

| policy | success | $ / task |
|---|---:|---:|
| always-continue | 0.917 | 0.0275 |
| stop-on-submit-and-visible-pass | 0.917 | 0.0270 |
| reference:stop-on-visible-pass-naive | 0.667 | 0.0134 |
| restart-after-1-failures | 0.667 | 0.0254 |
| restart-after-2-failures | 0.806 | 0.0302 |
| fixed-reset_context | 0.653 | 0.0171 |
| fixed-rollback | 0.431 | 0.0205 |
| fixed-restart | 0.431 | 0.0205 |
| fixed-stop | 0.542 | 0.0101 |
| fixed-restart_full | 0.736 | 0.0296 |
| reset-at-last | 0.861 | 0.0227 |
| accept-submit | 0.917 | 0.0263 |
| pomdp-exact (LOTO, lambda 0) | 0.917 | 0.0275 |
| pomdp-exact (LOTO, lambda 1) | 0.917 | 0.0275 |
| pomdp-exact (LOTO, lambda 3) | 0.917 | 0.0275 |
| pomdp-exact (LOTO, lambda 10) | 0.917 | 0.0256 |
| pomdp-exact (LOTO, lambda 30) | 0.861 | 0.0234 |
| pomdp-exact (LOTO, lambda 100) | 0.542 | 0.0101 |
| pomdp-exact (LOTO, lambda 300) | 0.542 | 0.0101 |
| pomdp-exact (LOTO, lambda 1000) | 0.542 | 0.0101 |
| progress-exact (LOTO, lambda 0) | 0.917 | 0.0275 |
| progress-exact (LOTO, lambda 1) | 0.917 | 0.0275 |
| progress-exact (LOTO, lambda 3) | 0.917 | 0.0276 |
| progress-exact (LOTO, lambda 10) | 0.917 | 0.0267 |
| progress-exact (LOTO, lambda 30) | 0.778 | 0.0200 |
| progress-exact (LOTO, lambda 100) | 0.542 | 0.0101 |
| progress-exact (LOTO, lambda 300) | 0.542 | 0.0101 |
| progress-exact (LOTO, lambda 1000) | 0.542 | 0.0101 |
| pomdp-qmdp (LOTO, lambda 0) | 0.917 | 0.0275 |
| pomdp-qmdp (LOTO, lambda 1) | 0.917 | 0.0275 |
| pomdp-qmdp (LOTO, lambda 3) | 0.917 | 0.0275 |
| pomdp-qmdp (LOTO, lambda 10) | 0.917 | 0.0263 |
| pomdp-qmdp (LOTO, lambda 30) | 0.861 | 0.0234 |
| pomdp-qmdp (LOTO, lambda 100) | 0.542 | 0.0101 |
| pomdp-qmdp (LOTO, lambda 300) | 0.542 | 0.0101 |
| pomdp-qmdp (LOTO, lambda 1000) | 0.542 | 0.0101 |
| progress-qmdp (LOTO, lambda 0) | 0.917 | 0.0275 |
| progress-qmdp (LOTO, lambda 1) | 0.917 | 0.0275 |
| progress-qmdp (LOTO, lambda 3) | 0.917 | 0.0276 |
| progress-qmdp (LOTO, lambda 10) | 0.917 | 0.0267 |
| progress-qmdp (LOTO, lambda 30) | 0.778 | 0.0200 |
| progress-qmdp (LOTO, lambda 100) | 0.542 | 0.0101 |
| progress-qmdp (LOTO, lambda 300) | 0.542 | 0.0101 |
| progress-qmdp (LOTO, lambda 1000) | 0.542 | 0.0101 |
| oracle, lambda 0 | 0.931 | 0.0226 |
| oracle, lambda 1 | 0.931 | 0.0226 |
| oracle, lambda 3 | 0.931 | 0.0226 |
| oracle, lambda 10 | 0.889 | 0.0172 |
| oracle, lambda 30 | 0.833 | 0.0145 |
| oracle, lambda 100 | 0.667 | 0.0108 |
| oracle, lambda 300 | 0.542 | 0.0101 |
| oracle, lambda 1000 | 0.542 | 0.0101 |
| simple stopper (leave-one-task-out) | 0.917 | 0.0263 |

Oracle frontier (11 distinct points; lambda = the sampled range giving each point): lambda 254-5.03e+03: 0.542 @ $0.0101; lambda 225-252: 0.583 @ $0.0103; lambda 137-222: 0.625 @ $0.0105; lambda 100-136: 0.667 @ $0.0108; lambda 53.3-98.9: 0.708 @ $0.0112; lambda 34.1-52.3: 0.750 @ $0.0120; lambda 31.7-34.1: 0.792 @ $0.0132; lambda 22.6-31.4: 0.833 @ $0.0145; lambda 18.2-21.7: 0.875 @ $0.0165; lambda 7.76-17.3: 0.889 @ $0.0172; lambda 0-3.88: 0.931 @ $0.0226

### swepro-heldout: SWE-bench Pro held-out, fitted on the new batch

Runs `runs/swepro-heldout/*`, fitted on `runs/swepro-hard2/*`. 5 tasks. Figure: `fig_swepro-heldout.png`.

| policy | success | $ / task |
|---|---:|---:|
| always-continue | 0.800 | 0.0147 |
| stop-on-submit-and-visible-pass | 0.800 | 0.0140 |
| reference:stop-on-visible-pass-naive | 0.800 | 0.0108 |
| restart-after-1-failures | 0.800 | 0.0165 |
| restart-after-2-failures | 0.800 | 0.0166 |
| fixed-reset_context | 0.800 | 0.0124 |
| fixed-rollback | 0.800 | 0.0179 |
| fixed-restart | 0.800 | 0.0179 |
| fixed-stop | 0.800 | 0.0090 |
| fixed-restart_full | 0.733 | 0.0221 |
| reset-at-last | 0.800 | 0.0162 |
| accept-submit | 0.800 | 0.0135 |
| pomdp-exact (dev-fit, lambda 0) | 0.800 | 0.0147 |
| pomdp-exact (dev-fit, lambda 1) | 0.800 | 0.0147 |
| pomdp-exact (dev-fit, lambda 3) | 0.800 | 0.0143 |
| pomdp-exact (dev-fit, lambda 10) | 0.800 | 0.0121 |
| pomdp-exact (dev-fit, lambda 30) | 0.800 | 0.0124 |
| pomdp-exact (dev-fit, lambda 100) | 0.800 | 0.0090 |
| pomdp-exact (dev-fit, lambda 300) | 0.800 | 0.0090 |
| pomdp-exact (dev-fit, lambda 1000) | 0.800 | 0.0090 |
| progress-exact (dev-fit, lambda 0) | 0.800 | 0.0147 |
| progress-exact (dev-fit, lambda 1) | 0.800 | 0.0147 |
| progress-exact (dev-fit, lambda 3) | 0.800 | 0.0151 |
| progress-exact (dev-fit, lambda 10) | 0.800 | 0.0139 |
| progress-exact (dev-fit, lambda 30) | 0.800 | 0.0091 |
| progress-exact (dev-fit, lambda 100) | 0.800 | 0.0090 |
| progress-exact (dev-fit, lambda 300) | 0.800 | 0.0090 |
| progress-exact (dev-fit, lambda 1000) | 0.800 | 0.0090 |
| pomdp-qmdp (dev-fit, lambda 0) | 0.800 | 0.0147 |
| pomdp-qmdp (dev-fit, lambda 1) | 0.800 | 0.0147 |
| pomdp-qmdp (dev-fit, lambda 3) | 0.800 | 0.0143 |
| pomdp-qmdp (dev-fit, lambda 10) | 0.800 | 0.0135 |
| pomdp-qmdp (dev-fit, lambda 30) | 0.800 | 0.0124 |
| pomdp-qmdp (dev-fit, lambda 100) | 0.800 | 0.0090 |
| pomdp-qmdp (dev-fit, lambda 300) | 0.800 | 0.0090 |
| pomdp-qmdp (dev-fit, lambda 1000) | 0.800 | 0.0090 |
| progress-qmdp (dev-fit, lambda 0) | 0.800 | 0.0147 |
| progress-qmdp (dev-fit, lambda 1) | 0.800 | 0.0147 |
| progress-qmdp (dev-fit, lambda 3) | 0.800 | 0.0151 |
| progress-qmdp (dev-fit, lambda 10) | 0.800 | 0.0139 |
| progress-qmdp (dev-fit, lambda 30) | 0.800 | 0.0091 |
| progress-qmdp (dev-fit, lambda 100) | 0.800 | 0.0090 |
| progress-qmdp (dev-fit, lambda 300) | 0.800 | 0.0090 |
| progress-qmdp (dev-fit, lambda 1000) | 0.800 | 0.0090 |
| oracle, lambda 0 | 0.800 | 0.0090 |
| oracle, lambda 1 | 0.800 | 0.0090 |
| oracle, lambda 3 | 0.800 | 0.0090 |
| oracle, lambda 10 | 0.800 | 0.0090 |
| oracle, lambda 30 | 0.800 | 0.0090 |
| oracle, lambda 100 | 0.800 | 0.0090 |
| oracle, lambda 300 | 0.800 | 0.0090 |
| oracle, lambda 1000 | 0.800 | 0.0090 |
| simple stopper (chosen on all of `runs/swepro-hard2/*`, played here) | 0.800 | 0.0135 |

Oracle frontier (1 distinct points; lambda = the sampled range giving each point): lambda 0-1e+06: 0.800 @ $0.0090

## 2. Termination lag in our data

"Done" at a decision point = stopping there passes the held-out tests (the progress POMDP's `done` state). Post-done spend = always-continue's cost minus the base trajectory's cost up to the first done decision point; it is split into base trajectory between decision points (the agent kept working on its own), the final continue branch after an unsubmitted last point (the agent had not stopped), and the final continue branch after the agent had submitted (the harness's `continue_after_submit` nudge, not the agent's own choice). Decision points are only at steps 10, 20 and the agent's submit/exit, so the first done point is at or after the true first solved step: these are lower bounds on post-solution spend.

| dataset | tasks | done at 1st point | done at any point | AC $/task | post-done $/task | share of all AC $ | share within done tasks | of which: base / final after unsubmitted / final after submit ($/task) | median post-done step share [IQR] | same, agent's own run (no post-submit nudge) | own-run post-done $ share of all AC $ |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---:|
| nov25-dev | 24 | 17 | 19 | 0.0118 | 0.0033 | 28% | 38% | 0.0016 / 0.0008 / 0.0008 | 33% [22%, 44%] | 23% [0%, 38%] | 21% |
| nov25-heldout | 9 | 1 | 1 | 0.0120 | 0.0001 | 1% | 18% | 0.0000 / 0.0000 / 0.0001 | 25% | 0% | 0% |
| swepro-hard | 24 | 8 | 11 | 0.0194 | 0.0031 | 16% | 40% | 0.0016 / 0.0008 / 0.0007 | 39% [29%, 54%] | 33% [17%, 50%] | 12% |
| swepro-hard2 | 24 | 13 | 19 | 0.0275 | 0.0048 | 18% | 29% | 0.0018 / 0.0018 / 0.0012 | 33% [17%, 42%] | 26% [9%, 38%] | 13% |
| swepro-heldout | 5 | 4 | 4 | 0.0147 | 0.0056 | 38% | 42% | 0.0040 / 0.0005 / 0.0011 | 51% [50%, 52%] | 47% [47%, 47%] | 31% |

First done decision point by kind (fixed = step 10/20, early_submit = the agent's own submit): nov25-dev: {'early_submit': 6, 'fixed': 13}; nov25-heldout: {'early_submit': 1}; swepro-hard: {'fixed': 10, 'early_submit': 1}; swepro-hard2: {'fixed': 16, 'early_submit': 3}; swepro-heldout: {'fixed': 4}.

### Continuing from a done decision point (the fix undone)

Every recorded repeat of the action from a done decision point; "not solved" = held-out tests fail at the end of the branch. Continue at a non-last point includes the base segment (repeat 0).

| dataset | action | samples after agent submit (not solved) | samples, not submitted (not solved) | done points with any unsolved continue | AC success on tasks done at some point |
|---|---|---:|---:|---:|---:|
| nov25-dev | continue | 48 (0) | 42 (0) | 0 of 30 | 1.000 |
| nov25-dev | reset_context | 48 (1) | 42 (0) | - | - |
| nov25-heldout | continue | 3 (0) | 0 (0) | 0 of 1 | 1.000 |
| nov25-heldout | reset_context | 3 (0) | 0 (0) | - | - |
| swepro-hard | continue | 21 (0) | 36 (0) | 0 of 19 | 1.000 |
| swepro-hard | reset_context | 21 (0) | 36 (1) | - | - |
| swepro-hard2 | continue | 42 (0) | 48 (0) | 0 of 30 | 1.000 |
| swepro-hard2 | reset_context | 42 (0) | 48 (2) | - | - |
| swepro-heldout | continue | 9 (0) | 15 (0) | 0 of 8 | 1.000 |
| swepro-heldout | reset_context | 9 (0) | 15 (0) | - | - |

Comparison (qualitative): the task brief summarizes arXiv 2611.14960 ("Termination Lag") as finding a median 35-60% of successful-run steps after the solution; that figure was not checked against the paper here. Our step share above is measured on a much coarser grid (at most two scheduled points plus the submit) and includes the harness's post-submit continuation, so the two are not directly comparable.

## 3. Would a simple stopper capture it?

Rule family (109 rules incl. never-stop): stop at the first decision point where every chosen condition holds, else always-continue. Conditions use only run-time signals from `policies/progress.py` and `policies/baselines.py`: submitted; visible tests pass (or the task has none); the agent's last test/build command passed (or did not fail); momentum not looping / idle; only at the last decision point. Selection: the cheapest rule whose mean success on the training tasks is at least always-continue's there (ties: the simplest). Training tasks = the other tasks (leave-one-task-out) on dev sets; the whole dev set for the held-out sets.

Captured = (AC cost - rule cost) / (AC cost - oracle cost), where the oracle is the per-task cheapest choice with success at least always-continue's on that task: stop-only (stop at some decision point, or continue) and any action.

| dataset | AC success / $ | stopper (cross-fit) success / $ | captured of stop-only / any-action oracle | stop-only oracle success / $ | any-action oracle success / $ | stop on agent submit success / $ (captured stop-only) | in-sample best rule (optimistic) |
|---|---|---|---|---|---|---|---|
| nov25-dev | 0.792 / 0.0118 | 0.750 / 0.0097 | 41% / 41% | 0.792 / 0.0066 | 0.792 / 0.0066 | 0.792 / 0.0108 (20%) | stop if where=last_only: 0.792 / 0.0092 |
| nov25-heldout | 0.111 / 0.0120 | 0.111 / 0.0097 | 38% / 38% | 0.111 / 0.0061 | 0.111 / 0.0061 | 0.111 / 0.0097 (38%) | stop if at first decision point: 0.111 / 0.0061 |
| swepro-hard | 0.597 / 0.0194 | 0.597 / 0.0185 | 14% / 13% | 0.597 / 0.0126 | 0.597 / 0.0123 | 0.597 / 0.0185 (14%) | stop if submitted=yes: 0.597 / 0.0185 |
| swepro-hard2 | 0.917 / 0.0275 | 0.917 / 0.0263 | 23% / 22% | 0.917 / 0.0221 | 0.917 / 0.0218 | 0.917 / 0.0263 (23%) | stop if submitted=yes: 0.917 / 0.0263 |
| swepro-heldout | 0.800 / 0.0147 | 0.800 / 0.0135 | 20% / 20% | 0.800 / 0.0090 | 0.800 / 0.0090 | 0.800 / 0.0135 (20%) | stop if at first decision point: 0.800 / 0.0090 |

Rules chosen across folds:

- nov25-dev (leave-one-task-out): stop if where=last_only x21; stop if check=passed x2; stop if visible=pass x1
- nov25-heldout (chosen on all of `runs/stage2-issues/stage2-issues-*`, played here): stop if where=last_only x9
- swepro-hard (leave-one-task-out): stop if submitted=yes x24
- swepro-hard2 (leave-one-task-out): stop if submitted=yes x24
- swepro-heldout (chosen on all of `runs/swepro-hard2/*`, played here): stop if submitted=yes x5

## 4. Reward where cost matters (lambda 0, 10, 30, 100, 300)

Reward = success - lambda x $ per task. At lambda a policy pays at most $1/lambda per extra expected solve (lambda 30: $0.033; 100: $0.01; 300: $0.0033), against $0.01-0.03 per task. `accept-submit` is the plain agent: it stops at the agent's own submit (and at an early exit), and continues at steps 10/20. POMDP = the status-update POMDP (`policies/pomdp.py`), progress = the progress-state POMDP (`policies/progress.py`), both exact, evaluated as in section 1. Brackets: paired 95% bootstrap interval of the POMDP's reward minus the best baseline's at that lambda (tasks resampled, 2,000 draws, seed 238; the best baseline is the highest-reward policy in `policies.baselines`, as in the progress reports). The oracle uses held-out results (upper bound).

| dataset | lambda | always-continue | accept-submit | stop-on-submit-and-visible-pass | best baseline | POMDP (exact) [vs best] | progress (exact) [vs best] | oracle |
|---|---:|---:|---:|---:|---|---|---|---:|
| nov25-dev | 0 | 0.792 | 0.792 | 0.792 | always-continue 0.792 | 0.778 [-0.042, +0.000] | 0.778 [-0.056, +0.028] | 0.819 |
| nov25-dev | 10 | 0.674 | 0.684 | 0.683 | accept-submit 0.684 | 0.661 [-0.063, +0.008] | 0.645 [-0.135, +0.029] | 0.749 |
| nov25-dev | 30 | 0.439 | 0.469 | 0.467 | reference:stop-on-visible-pass-naive 0.537 | 0.483 [-0.127, -0.002] | 0.520 [-0.105, +0.054] | 0.608 |
| nov25-dev | 100 | -0.385 | -0.285 | -0.290 | fixed-stop 0.112 | 0.112 [+0.000, +0.000] | 0.112 [+0.000, +0.000] | 0.138 |
| nov25-dev | 300 | -2.739 | -2.439 | -2.454 | fixed-stop -1.081 | -1.081 [+0.000, +0.000] | -1.081 [+0.000, +0.000] | -1.081 |
| nov25-heldout | 0 | 0.111 | 0.111 | 0.111 | fixed-restart_full 0.259 | 0.111 [-0.370, +0.000] | 0.111 [-0.370, +0.000] | 0.259 |
| nov25-heldout | 10 | -0.009 | 0.014 | 0.012 | fixed-restart_full 0.097 | 0.011 [-0.321, +0.067] | -0.025 [-0.354, +0.047] | 0.170 |
| nov25-heldout | 30 | -0.249 | -0.181 | -0.187 | fixed-stop -0.072 | -0.087 [-0.044, +0.000] | -0.087 [-0.044, +0.000] | 0.000 |
| nov25-heldout | 100 | -1.090 | -0.863 | -0.883 | fixed-stop -0.499 | -0.499 [+0.000, +0.000] | -0.499 [+0.000, +0.000] | -0.499 |
| nov25-heldout | 300 | -3.491 | -2.812 | -2.871 | fixed-stop -1.720 | -1.720 [+0.000, +0.000] | -1.720 [+0.000, +0.000] | -1.720 |
| swepro-hard | 0 | 0.597 | 0.542 | 0.597 | always-continue 0.597 | 0.597 [+0.000, +0.000] | 0.597 [+0.000, +0.000] | 0.681 |
| swepro-hard | 10 | 0.403 | 0.372 | 0.411 | stop-on-submit-and-visible-pass 0.411 | 0.375 [-0.106, +0.000] | 0.403 [-0.012, -0.003] | 0.544 |
| swepro-hard | 30 | 0.016 | 0.031 | 0.037 | fixed-stop 0.074 | -0.098 [-0.247, -0.100] | 0.016 [-0.144, +0.024] | 0.271 |
| swepro-hard | 100 | -1.341 | -1.160 | -1.269 | fixed-stop -0.531 | -0.531 [+0.000, +0.000] | -0.531 [+0.000, +0.000] | -0.464 |
| swepro-hard | 300 | -5.216 | -4.562 | -5.001 | fixed-stop -2.260 | -2.260 [+0.000, +0.000] | -2.260 [+0.000, +0.000] | -2.256 |
| swepro-hard2 | 0 | 0.917 | 0.917 | 0.917 | always-continue 0.917 | 0.917 [+0.000, +0.000] | 0.917 [+0.000, +0.000] | 0.931 |
| swepro-hard2 | 10 | 0.641 | 0.654 | 0.647 | accept-submit 0.654 | 0.661 [+0.001, +0.014] | 0.650 [-0.007, -0.001] | 0.717 |
| swepro-hard2 | 30 | 0.091 | 0.128 | 0.108 | reference:stop-on-visible-pass-naive 0.265 | 0.158 [-0.398, +0.097] | 0.176 [-0.389, +0.114] | 0.397 |
| swepro-hard2 | 100 | -1.837 | -1.712 | -1.778 | fixed-stop -0.472 | -0.472 [+0.000, +0.000] | -0.472 [+0.000, +0.000] | -0.413 |
| swepro-hard2 | 300 | -7.344 | -6.968 | -7.168 | fixed-stop -2.500 | -2.500 [+0.000, +0.000] | -2.500 [+0.000, +0.000] | -2.500 |
| swepro-heldout | 0 | 0.800 | 0.800 | 0.800 | always-continue 0.800 | 0.800 [+0.000, +0.000] | 0.800 [+0.000, +0.000] | 0.800 |
| swepro-heldout | 10 | 0.653 | 0.665 | 0.660 | fixed-stop 0.710 | 0.679 [-0.068, -0.001] | 0.661 [-0.083, -0.018] | 0.710 |
| swepro-heldout | 30 | 0.360 | 0.395 | 0.381 | fixed-stop 0.530 | 0.427 [-0.228, -0.002] | 0.528 [-0.006, +0.000] | 0.530 |
| swepro-heldout | 100 | -0.666 | -0.551 | -0.598 | fixed-stop -0.101 | -0.101 [+0.000, +0.000] | -0.101 [+0.000, +0.000] | -0.101 |
| swepro-heldout | 300 | -3.597 | -3.253 | -3.393 | fixed-stop -1.903 | -1.903 [+0.000, +0.000] | -1.903 [+0.000, +0.000] | -1.903 |

POMDP rows whose whole interval vs. the best baseline is above 0 (exact and QMDP, all datasets): swepro-hard2 lambda 10 pomdp-exact. QMDP rewards and intervals are in `results.json` (`lambda_table`).

accept-submit stops at early exits (the plain agent's run ends there too); it equals section 3's "stop on agent submit" rule, which continues there, on every dataset without early exits (checked by the script). With early exits: swepro-hard (4 early-exit points): accept-submit 0.542 / $0.0170, continuing at early exits 0.597 / $0.0185.

## Caveats

- Small samples: 24 dev tasks per set, 9 and 5 held-out tasks, ~3 repeats per branch. No intervals here; see the progress reports for bootstrap intervals.
- Decision points are coarse (steps 10/20 and the agent's submit/exit); a finer stopper could save more, so the oracle and termination-lag numbers are lower bounds on what stopping could save.
- Always-continue after an agent's own submission is the harness nudging it on; the agent's own behavior is closer to `stop on agent submit`.
- Oracle and stop-only oracle use held-out results and are upper bounds, not policies.
