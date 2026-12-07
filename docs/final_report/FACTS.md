# Final report fact sheet

The single authority for every number, date and citation in `final_report.tex`. Add a fact here, with its source, before using it in the report. `python3 docs/final_report/check_facts.py` fails if the report contains a number that isn't listed here.

Format: one fact per row. The **Value** column holds the exact string used in the report.

## Data and cost

| Fact | Value | Source |
|---|---|---|
| Total logged spend, all stages (Nov 30) | $19.97 | `spend/ledger.jsonl` (sum of `cost_usd`) |
| Logged calls (ledger rows, Nov 30) | 21,597 | `spend/ledger.jsonl` |
| Team spend cap | $30 | `harness/config/pilot.toml` `max_total_cost_usd` |
| Total logged spend, all stages (Dec 1, after DeepSWE) | $59.98 | `spend/ledger.jsonl` (sum of `cost_usd`) |
| Logged calls (ledger rows, Dec 1) | 32,871 | `spend/ledger.jsonl` |
| Total logged spend, all stages (Dec 2, after STOPGRID) | $60.52 | `spend/ledger.jsonl` (sum of `cost_usd`) |
| Logged calls (ledger rows, Dec 2) | 33,337 | `spend/ledger.jsonl` |
| DeepSWE collection spend (ledger rows with run_id deepswe*, incl. cut-off work) | $41.46 | `spend/ledger.jsonl` |
| Spend cap (approved by Andres for DeepSWE, Nov 29; set for STOPGRID on Dec 1, team to confirm) | $100 | `harness/config/pilot.toml` `[deepswe.budget]`; `harness/config/stopgrid.toml` |
| SWE-bench Pro dev tasks | 24 | `results/progress/swepro-hard2/REPORT.md` |
| SWE-bench Pro held-out tasks | 5 | `results/progress/swepro-heldout/REPORT.md` |
| SWE-rebench dev tasks | 24 | `results/progress/nov25-dev/REPORT.md` |
| SWE-rebench held-out tasks | 9 | `results/heldout/REPORT.md` |
| SWE-bench Pro 32k recollection | 5,590 calls, $6.30 | `results/swepro/NOTES.md` line 114 |
| SWE-bench Pro 4k collection | 5,180 calls, $4.48; 720 graded outcomes | `results/swepro/NOTES.md` line 13 |
| SWE-bench Pro 4k runs ending in RepeatedFormatError | 61 of 614 rollout rows (10%) | `results/swepro/NOTES.md` |
| Schedule | 30-step cap; decision points at steps 10, 20 and submit/exit; 10-step branches; 3 repeats | `README.md` "Decisions already made" |
| RefactorBench stage 1 | 55 of 60 runs submitted before the first decision point | status update; `runs/stage1/REPORT.md` |

## Results (held-out success, λ = 0)

| Fact | Value | Source |
|---|---|---|
| SWE-rebench dev: always-continue / oracle / progress-exact | 0.792 / 0.819 / 0.778 | `results/progress/nov25-dev/REPORT.md` |
| SWE-bench Pro 4k: always-continue / oracle | 0.597 / 0.681 | `results/progress/swepro-hard/REPORT.md` |
| SWE-bench Pro 32k: always-continue / oracle / progress-exact | 0.917 / 0.931 / 0.917 | `results/progress/swepro-hard2/REPORT.md` |
| SWE-bench Pro 32k cost per task: always-continue / oracle | $0.0275 / $0.0226 | `results/progress/swepro-hard2/REPORT.md` |
| SWE-rebench held-out: always-continue / fixed restart_full | 0.111 / 0.259 [0.04, 0.56] | `results/heldout/REPORT.md` |
| SWE-bench Pro held-out: every policy except fixed-restart_full (corrected Nov 30: the old row said "every policy") | 0.800; fixed-restart_full 0.733 | `results/progress/swepro-heldout/REPORT.md`; `results/cost_frontier/REPORT.md` §1 (swepro-heldout table) |

## Headroom (`results/headroom/REPORT.md`, section 2; paired task bootstrap, 2,000 resamples)

Cross-fit oracle = choose on 2 of 3 repeats, score on the third. It is slightly pessimistic (it chooses on fewer repeats), so the true headroom lies between the cross-fit and in-sample values.

| Fact | Value | Source |
|---|---|---|
| SWE-rebench dev: in-sample oracle − continue / cross-fit oracle − continue | +0.028 [+0.000, +0.083] / +0.000 [-0.042, +0.042] | headroom §2 |
| SWE-rebench held-out: same | +0.148 [+0.000, +0.370] / +0.111 [+0.000, +0.333] | headroom §2 |
| SWE-bench Pro 4k: same | +0.083 [+0.000, +0.194] / +0.028 [-0.042, +0.125] | headroom §2 |
| SWE-bench Pro 32k: same | +0.014 [+0.000, +0.042] / -0.028 [-0.069, +0.000] | headroom §2 |
| SWE-bench Pro 32k: cross-fit oracle / with ties broken toward continue | 0.889 / 0.917 | headroom §2 |
| SWE-bench Pro 32k: best fixed action at the first point | fixed-restart_full 0.736, -0.181 [-0.306, -0.069] | headroom §2 |
| Tasks where the in-sample oracle beats continue | 1 of 24 (rebench dev), 3 of 24 (Pro 4k), 1 of 24 (Pro 32k) | headroom §2 |
| Environment-failure hypothesis (Pro 4k) | not supported: exact permutation p = 0.455; 6 environment / 5 agent failing episodes | headroom §4 |

## Cost and stopping (`results/cost_frontier/REPORT.md`)

| Fact | Value | Source |
|---|---|---|
| λ units | at λ a policy pays at most $1/λ per extra expected solve | cost_frontier "Units of lambda" |
| SWE-bench Pro 32k: always-continue vs stop/continue-only oracle at equal success | 0.917 / $0.0275 vs 0.917 / $0.0221 | cost_frontier §1 |
| Fresh-repeat (cross-fit) oracle cost frontier, Figure 3 (added Dec 6) | same plans and reward as the hindsight frontier, chosen on 2 repeats and scored on the 3rd; lambda = 0 end 0.889 (Pro 32k) / 0.792 (SWE-rebench), equal to the headroom cross-fit values; never above the hindsight frontier; 20 / 8 distinct points | `results/cost_frontier/fresh_frontier.json`; `python -m policies.fresh_frontier` (asserts the hindsight frontier reproduces `results/cost_frontier/results.json`) |
| Tasks done at the first decision point | 17 of 24 (rebench dev), 8 of 24 (Pro 4k), 13 of 24 (Pro 32k) | cost_frontier §2 |
| Share of always-continue spend after the first done point | 28% (rebench dev), 16% (Pro 4k), 18% (Pro 32k) | cost_frontier §2 |
| Continue samples from a done point that ended unsolved | 0 in every dataset | cost_frontier §2 |
| Best cross-fit stop rule on SWE-bench Pro | stop when the agent submits; captures 14% (4k) and 23% (32k) of the stop/continue oracle's saving | cost_frontier §3 |

## Plain-agent baseline `accept-submit` (added Nov 30; `results/cost_frontier/REPORT.md` §1)

accept-submit stops at the agent's own submit and at an early exit, and continues at steps 10/20. always-continue instead rejects the submit (the harness nudges the agent on). Success is held-out success; $ is mean cost per task.

| Fact | Value | Source |
|---|---|---|
| SWE-rebench dev: accept-submit vs always-continue | 0.792 / $0.0108 vs 0.792 / $0.0118 | cost_frontier §1 |
| SWE-rebench held-out: same | 0.111 / $0.0097 vs 0.111 / $0.0120 | cost_frontier §1 |
| SWE-bench Pro 4k: same | 0.542 / $0.0170 vs 0.597 / $0.0194 | cost_frontier §1 |
| SWE-bench Pro 32k: same | 0.917 / $0.0263 vs 0.917 / $0.0275 | cost_frontier §1 |
| SWE-bench Pro held-out: same | 0.800 / $0.0135 vs 0.800 / $0.0147 | cost_frontier §1 |
| accept-submit cost saving vs always-continue where success is equal (4 of 5 datasets) | 5–19% (Pro 32k 4.5%, SWE-rebench held-out 18.9%) | computed from cost_frontier §1 (`results/cost_frontier/results.json` baselines) |
| SWE-bench Pro 4k: accept-submit's loss comes from its 4 early-exit stops; continuing there instead gives | 0.597 / $0.0185 | cost_frontier §4 (last paragraph) |

## All-fail share (`results/headroom/REPORT.md` §5; Xu et al. 2026)

All-fail decision point: every action fails the held-out tests on every repeat. All-fail task: every decision point is all-fail.

| Fact | Value | Source |
|---|---|---|
| SWE-rebench dev: all-fail decision points / tasks | 9 of 42 (0.214) / 4 of 24 (0.167) | headroom §5 |
| DeepSWE: all-fail decision points / tasks (added Dec 6) | 16 of 39 / 6 of 20 | `results/deepswe/analysis/results.json` `all_fail` |
| SWE-rebench held-out: same | 13 of 17 (0.765) / 6 of 9 (0.667) | headroom §5 |
| SWE-bench Pro 4k: same | 14 of 45 (0.311) / 6 of 24 (0.250) | headroom §5 |
| SWE-bench Pro 32k: same | 4 of 46 (0.087) / 1 of 24 (0.042) | headroom §5 |
| SWE-bench Pro held-out: same | 1 of 9 (0.111) / 1 of 5 (0.200) | headroom §5 |

## Reward where cost matters (`results/cost_frontier/REPORT.md` §4; reward = success − λ·$; paired 95% interval vs the best baseline)

| Fact | Value | Source |
|---|---|---|
| λ grid of the table | 0, 10, 30, 100, 300 | cost_frontier §4 |
| λ × always-continue cost per task, at λ = 10 / λ = 100 | 0.118 / 0.120 / 0.194 / 0.275 / 0.147 (range 0.12 to 0.28) / 1.18 to 2.75 (all above 1) (nov25-dev / nov25-heldout / swepro-hard / swepro-hard2 / swepro-heldout); fixed-stop = always stop at the first decision point | `results/cost_frontier/REPORT.md` first table ("lambda x that cost"); `policies/cost_frontier.py` line 562 |
| POMDP intervals vs the best baseline entirely above 0 (5 datasets × 5 λ × 4 variants, exact and QMDP) | 1 of 100: SWE-bench Pro 32k, λ = 10, status-update POMDP (exact) | cost_frontier §4 |
| SWE-bench Pro 32k, λ = 10: status-update POMDP (exact) vs accept-submit (best baseline) | 0.661 vs 0.654, [+0.001, +0.014] | cost_frontier §4 |
| SWE-bench Pro 32k, λ = 10: progress POMDP (exact) vs accept-submit | 0.650, [-0.007, -0.001] | cost_frontier §4 |
| SWE-rebench dev, λ = 10: best baseline; POMDP / progress (exact) | accept-submit 0.684; 0.661 [-0.063, +0.008] / 0.645 [-0.135, +0.029] | cost_frontier §4 |
| λ = 30: best baseline on the dev sets | naive visible-pass stop (reference rule) 0.537 (SWE-rebench dev), 0.265 (Pro 32k); fixed-stop 0.074 (Pro 4k) | cost_frontier §4 |
| λ = 100 and 300: best baseline, and both POMDPs | fixed-stop on every dataset; both POMDPs equal it (interval [+0.000, +0.000]) | cost_frontier §4 |
| SWE-bench Pro 32k, λ = 0 / 10 / 30 / 100 / 300: always-continue vs accept-submit | 0.917 / 0.641 / 0.091 / -1.837 / -7.344 vs 0.917 / 0.654 / 0.128 / -1.712 / -6.968 | cost_frontier §4 |

## Figures (`docs/final_report/make_figures.py`, from the results.json files)

| Fact | Value | Source |
|---|---|---|
| Fig. state × action (SWE-bench Pro 32k), redrawn at equal step budget (corrected Nov 30: the old row said continue is "not best in none (restart_full 0.57 vs continue 0.52, n = 7)"; that compared a 10-step continue with a 20-step restart_full, see structure §1 "The 'none' state on swepro-hard2") | continue best in every state within each budget group; continue_to_end best at equal horizon | `results/structure/results.json` (`figure`); `make_figures.py` |
| Fig. state × action: decision points per state | done 30, partial 8, none 7, broken 1 | `results/structure/REPORT.md` §0; same as `results/progress/swepro-hard2/results.json` `n_by_state` |
| Fig. state × action: equal-horizon points; the other points | 18 of 46 points reach step 20; at the other 28 restart_full had 5.6 more steps and was beaten by continue_to_end at 12, tied 16, won 0 | structure §0 (swepro-hard2 row) and §1 (swepro-hard2 "restart_full longer", all: +0.190 (n 28, 12/16/0), extra steps 5.6) |

## Added for the report draft (Nov 30)

Copied from the generated reports named in the Source column.

| Fact | Value | Source |
|---|---|---|
| Worker | Claude Haiku 5.5, temperature 1 (the only value it accepts) | `README.md` "Decisions already made"; `harness/config/pilot.toml` |
| λ = 0 success, status-update POMDP (exact) / progress POMDP (exact) | SWE-rebench dev 0.778 / 0.778; SWE-rebench held-out 0.111 / 0.111; Pro 4k 0.597 / 0.597; Pro 32k 0.917 / 0.917; Pro held-out 0.800 / 0.800 | cost_frontier §4 (λ = 0 rows) |
| Cross-fit oracle success, λ = 0 | SWE-rebench dev 0.792; SWE-rebench held-out 0.222; Pro 4k 0.625; Pro 32k 0.889; Pro held-out 0.800 | headroom §2 |
| SWE-bench Pro held-out: in-sample oracle | 0.800 | headroom §2 |
| Decomposition: task-level T−C / decision-point Ocf−T / in-sample optimism Ois−Ocf | SWE-rebench dev -0.014 [-0.056, +0.028] / +0.014 [+0.000, +0.042] / +0.028 [+0.000, +0.069]; Pro 4k +0.000 [-0.056, +0.069] / +0.028 [+0.000, +0.083] / +0.056 [+0.014, +0.111]; Pro 32k -0.028 [-0.069, +0.000] / +0.000 [-0.042, +0.042] / +0.042 [+0.000, +0.083] | headroom §3 |
| SWE-rebench held-out: fixed-restart_full − always-continue | +0.148 [+0.000, +0.370]; the in-sample oracle picks restart_full on 2 of 9 tasks | headroom §2 |
| SWE-rebench held-out: frozen status-update POMDP vs best baseline (fixed-restart_full), λ = 0 | 0.111, [-0.370, +0.000] | `results/heldout/REPORT.md` |
| Observation ablation, λ = 0 | a model fitted with no observations has the same success as the full model on every dataset (progress POMDP: all 5; status-update POMDP: the 3 dev sets) | progress REPORTs "Ablation (exact)"; `results/nov25`, `results/swepro`, `results/swepro2` REPORT "Observation ablation" |
| Rollback check (SWE-rebench dev + held-out + Pro 32k) | 48 decision points where rollback differs from restart: never beats the best other action; ties 43, loses 5 | `results/swepro/NOTES.md` "Rollback" (32k section) |
| SWE-bench Pro reference-fix check | reference fix passes held-out grading on all 24 dev tasks; untouched repo fails | `results/swepro/NOTES.md` finding 1 |
| SWE-bench Pro visible tests | 6 of 24 tasks have none; in 11 of the 18 others the reference fix makes visible tests fail | `results/swepro/NOTES.md` finding 4 |
| SWE-bench Pro batches | 4k batch: 4,096 output tokens, 2 CPUs; 32k batch: 32,768 output tokens, 6 CPUs, 0 RepeatedFormatError rows, 0 command timeouts | `results/swepro/NOTES.md`; headroom §4 |
| RefactorBench subset | 16 tasks (requests + flask) | `README.md` benchmark table |
| SWE-rebench probe | 13 of 24 probe runs unsolved; 2 tasks dropped for overly strict tests | `README.md` benchmark table; status update |
| DeepSWE trial | 3 tasks; Haiku 5.5 and Sonnet 5.5 each solve 2 of 3; not adopted | `README.md` benchmark table |
| Smoothing | status-update POMDP add-α α = 1.0, shrinkage β = 2.0; progress POMDP α = 0.5, β = 2.0; momentum window 10 steps, looping = 3 repeats | `policies/pomdp.py` `fit()`; `policies/progress.py` lines 47–48 |
| Srinivasan et al. abstract (opened Nov 30) | 147,002 traces; continuation beats both restart policies at a 75k-token cap in all four settings and in 216 of 224 budget-threshold configurations; within-task discrimination near chance (AUC ≈ 0.50) | arXiv:2610.35971 abstract |
| Exact vs QMDP at λ = 0 | same success for both models on every dataset | cost_frontier §1 (λ = 0 rows) |
| Agent command time limit | 120 s (2 minutes) | `harness/config/pilot.toml` `command_timeout_s` |
| Cim et al. abstract (opened Nov 30) | continued work undoes a correct patch in 1–8% of cases | arXiv:2611.14960 abstract |
| Wang et al. abstract (opened Dec 4) | SWE-bench Verified, mini-swe-agent, Qwen3.6-27B: learned early-failure monitor + restart that may reuse the interrupted run's diff raises resolution 66.6% → 71.8% at a 25% target false-positive rate; a cold restart reaches 66.8% | arXiv:2608.03222 abstract and §4.1 |

## Value of information (added Nov 30 for report v2; `results/voi/REPORT.md`)

Gains are in reward over always-continue, paired 95% task bootstrap. "Perfect info" = the progress POMDP's own fitted model acting on the true progress state (voi §2). Recovery set = continue, reset_context, rollback, restart, restart_full; stopping set = continue, stop. Dataset order nov25-dev / swepro-hard (Pro 4k) / swepro-hard2 (Pro 32k) unless stated.

| Fact | Value | Source |
|---|---|---|
| Perfect info, recovery, λ = 0 | nov25-dev -0.014 [-0.042, +0.000]; nov25-heldout +0.000 [+0.000, +0.000]; swepro-hard -0.028 [-0.111, +0.028]; swepro-hard2 -0.028 [-0.083, +0.000]; swepro-heldout +0.000 [+0.000, +0.000]; gain <= 0 on 5 datasets, interval above 0 on 0 | voi "Headline" table and counts |
| Perfect info, recovery, λ = 0: in-sample state-map cap | +0.028 / +0.083 / +0.000 (dev); nov25-heldout +0.148 | voi "Headline" (cap after the semicolon) |
| Perfect info, stopping, λ = 10 (dev) | +0.033 [+0.019, +0.050] / +0.031 [+0.016, +0.047] / +0.048 [+0.031, +0.065]; interval above 0 on 4 of 5 datasets | voi "Headline" |
| Best observable stop-only policy, λ = 10 (dev, picked in-sample) | accept-submit +0.010 [+0.007, +0.013] / stopNB-seg +0.017 [+0.008, +0.028] / stopNB-seg +0.020 [+0.010, +0.031] | voi "Headline" |
| Share of the perfect-info stopping gain captured: best observable / best baseline (dev) | 31% / 31%; 55% / 23%; 41% / 26% (range 23–55%) | voi "Headline" |
| Stopping at λ = 0 cannot gain | continuing from a done point never failed | voi "Headline" preamble |
| Bound at λ = 0 (all actions): cross-fit oracle − best baseline | nov25-dev +0.000 [-0.042, +0.042]; nov25-heldout -0.037 [-0.111, +0.000]; swepro-hard +0.028 [-0.042, +0.125]; swepro-hard2 -0.028 [-0.069, +0.000]; swepro-heldout +0.000 [+0.000, +0.000] (none above 0) | voi §1 "Action set: all", λ = 0 rows |
| Alternative formulations | 6: stopNB, stopNB-rich, stopNB-seg (two-state done / not done, naive Bayes), fqi-stop, fqi-full (fitted Q iteration on 23 run-time features), tasktype; specified before their results were seen | voi §3 "Alternative formulations" |
| Observable policies vs best baseline (12 policies × 5 datasets × 6 λ) | 360 intervals; 85 identical on every task; of the other 275, 2 above 0 and 117 below; about 6.9 expected above 0 by chance | voi §5 |
| The 2 intervals above 0 | swepro-hard2 λ = 10: pomdp-exact +0.007 [+0.001, +0.014]; stopNB-seg +0.007 [+0.001, +0.015] | voi §5 |
| "done" detection at unsubmitted points, naive Bayes out-of-sample AUC | 0.44 [0.21, 0.71] (14/23) / 0.58 [0.32, 0.82] (12/30) / 0.72 [0.53, 0.88] (16/31) | voi §4 "Target: done" |
| "done" detection: visible tests pass alone (AUC) | 0.43 / 0.36 / 0.42 | voi §4 "Target: done" |
| Stopping threshold p* = (s_N − λc)/(1 − s_D + s_N) | s_D 1.00 on all three dev sets; p* at λ = 0 1.00; base rate 0.61 / 0.40 / 0.52; p* at λ = 10 0.66 (above p*: 7 done of 11) / 0.77 (1 of 2) / 0.76 (7 of 7); unsubmitted points (done) 23 (14) / 30 (12) / 31 (16) | voi §4 "The stopping threshold" |

## Action structure at equal step budget (added Nov 30; `results/structure/REPORT.md`)

Pooled over the five datasets; diff = success(a) − success(b) at the same decision points; n = decision points.

| Fact | Value | Source |
|---|---|---|
| continue − reset_context, 10 steps each | done +0.015 [+0.000, +0.034] (n 88); not done +0.085 [+0.019, +0.150] (n 71) | structure §1 Summary |
| reset_context − rollback, 10 steps each | done +0.030 [+0.000, +0.087] (n 45); not done +0.012 [-0.067, +0.099] (n 28) | structure §1 Summary |
| rollback − restart, 10 steps each | done +0.444 [+0.326, +0.553] (n 45); not done +0.060 [-0.044, +0.167] (n 28) | structure §1 Summary |
| continue − restart, 10 steps each | done +0.383 [+0.282, +0.491] (n 88); not done +0.202 [+0.088, +0.320] (n 71) | structure §1 Summary |
| continue_to_end − restart_full, equal horizon (both to step 30) | done +0.583 [+0.472, +0.719] (n 24); not done +0.344 [+0.106, +0.570] (n 30); all +0.451 [+0.317, +0.583] (n 54) | structure §1 Summary; pooled "Rest of the run" table, row all |
| continue_to_end − restart_full, restart_full has more steps (unequal) | done +0.182 [+0.091, +0.281] (n 64); not done -0.065 [-0.167, +0.022] (n 41) | structure §1 Summary |
| restart_full − restart (budget effect, same start), all states | +0.149 [+0.079, +0.227] (n 132) | structure §1 pooled "Rest of the run" table, row all |
| Ordering violations | 20 cells violate the ordering, 11 at 10 steps and 0 at equal horizon; 0 have an interval excluding 0 on at least 3 tasks | structure §1 "Where the ordering fails" |
| swepro-hard2, none state (the old figure's exception) | 7 points: 10-step continue 0.524, continue_to_end 0.857, restart_full 0.571; 6 equal-horizon points: continue_to_end 0.833, restart_full 0.556 | structure §1 "The 'none' state on swepro-hard2" |
| Harm from a done point, pooled (unsolved / samples) | continue 0 / 264 (one-sided 95% upper 0.011); continue_to_end 0 / 162; reset_context 4 / 264; rollback 5 / 135; restart 101 / 264; restart_full 77 / 264 | structure §2, pooled rows |
| Rescue rate (cross-fit recovery gain / failure mass), pooled | 0.091 [+0.000, +0.209]; of 27 stuck task-datasets, 4 positive cross-fit recovery gain, 1 negative | structure §4 |
| Rescued folds by action | restart_full 6, restart 2, reset_context 0, rollback 0 | structure §4 "Which actions carry the cross-fit gain" |
| SWE-bench Pro 4k → 32k, same 24 tasks: always-continue | 0.597 → 0.917, +0.319 [+0.139, +0.500]; tasks up / same / down 9 / 15 / 0; sign p 0.0039 | structure §3 |
| SWE-bench Pro: always-continue 32k − in-sample oracle 4k | +0.236 [+0.083, +0.403] | structure §3 |
| SWE-bench Pro 4k → 32k: all-fail decision points | 14/45 → 4/46 | structure §3 |
| SWE-bench Pro 4k → 32k: what else changed | max_output_tokens 4096 → 32768; cpus 2.0 → 6.0; code_commit 2bf3204 → e9e539a; each batch has its own base runs; cold builds took 185-202 s at 2 CPUs, over the 120 s command limit | structure §3 "What else changed" (cold builds: `harness/config/pilot.toml`) |

## False acceptance and the flag action (added Nov 30; `results/false_acceptance/REPORT.md`, pre-registration `docs/FALSE_ACCEPTANCE_PLAN.md`)

Reward R = S − c·FA − λ·cost; flag: S = FA = 0. Dev order nov25-dev / swepro-hard / swepro-hard2.

| Fact | Value | Source |
|---|---|---|
| Primary (pre-registered): POMDP+flag exact − best baseline, c = 1, λ = 0, pooled dev | -0.046 [-0.120, +0.028]; not positive | false_acceptance "Bottom line", "Primary comparison" |
| Held-out confirmation, pooled | C1 POMDP+flag -0.148 [-0.370, +0.000]; C2 G3 gate-submitted (rule chosen on dev) -0.130 [-0.315, +0.000]; not confirmed | false_acceptance "Confirmation on the held-out sets" |
| Flag rules defined in the plan | 8: R1–R5 (decision point), G1–G3 (end-of-run gate); plus always-flag | `docs/FALSE_ACCEPTANCE_PLAN.md` "Policies" |
| Hindsight room: cross-fit oracle − best baseline, c = 1, λ = 0, pooled dev | +0.157 [+0.042, +0.278] | false_acceptance "Bottom line" |
| Flag threshold | flag optimal iff P < τ = (c + λκ)/(1 + c); for stop τ = c/(1 + c) = 1/2 at c = 1 | false_acceptance "Mechanism" |
| Dev base rates | 0.79, 0.60, 0.92 | false_acceptance "Bottom line" |
| POMDP's leave-one-out P̂ at the last point: AUC; share of last points with P̂ < 1/2 | 0.516, 0.436, 0.773; 0.04, 0.29, 0.00 | false_acceptance "Bottom line" and "Can run-time signals estimate P" |
| Secondary tally | S1 POMDP+flag vs best baseline (dev): 1 of 79 above 0, 14 below; S2 rules vs best baseline (dev): 6 of 360 above 0, 173 below | false_acceptance "Multiple-comparisons tally" |
| Origin of the hypothesis | a post-hoc look at SWE-bench Pro 4k (disclosed in the plan) | false_acceptance header; plan "Where the hypothesis came from" |

## DeepSWE (added Dec 1; `results/deepswe/analysis/REPORT.md`, `python -m policies.deepswe`)

Andres's collection: 20 tasks, 60-step cap, decision points at steps 20 and 40, 20-step branches, no visible tests. Kept apart from the five datasets above.

| Fact | Value | Source |
|---|---|---|
| DeepSWE tasks / decision points | 20 / 39 | header |
| λ = 0 success, status-update POMDP (exact) / progress POMDP (exact) | 0.433 / 0.433 (same as always-continue; so the two variants tie on all six datasets) | `results/deepswe/full/REPORT.md` λ = 0 table (pomdp-exact); `results/progress/deepswe-full/REPORT.md` "lambda = 0" (progress-exact) |
| Always-continue success (λ = 0) | 0.433 | "Bound on any policy" |
| In-sample oracle / cross-fit oracle / cross-fit with ties to continue | 0.567 / 0.433 / 0.500 | "Bound on any policy" |
| In-sample oracle − always-continue | +0.133 [+0.033, +0.267] | "Bound on any policy" |
| Cross-fit oracle − always-continue | +0.000 [-0.117, +0.150] | "Bound on any policy" |
| Tasks where every action fails everywhere | 6 of 20 | "Bound on any policy" |
| Perfect state info, recovery, λ = 0 | -0.083 [-0.217, +0.000] | "Value of perfect state information" |
| Perfect state info, stopping, λ = 1 / λ = 3 | -0.010 [-0.096, +0.045] / +0.192 [-0.001, +0.374] | "Value of perfect state information" |
| Always-continue mean cost per task | $0.227 | "Value of perfect state information" |
| States at decision points | done 7, partial 20, none 6, broken 6 | "Value of perfect state information" |
| "done" detection, naive Bayes out-of-sample AUC | 0.73 [0.63, 0.86] (5 done of 31 points) | "Detecting already done" |
| continue_to_end − restart_full, equal horizon | +0.264 [+0.056, +0.486] (24 points, 12 tasks) | "Continue vs full restart" |
| continue_to_end − restart_full where restart_full had more steps | -0.067 [-0.156, +0.000] (15 points) | "Continue vs full restart" |
| Continue from a solved state | 1.000 (7 points) | "Continue vs full restart" |
| Tasks only a fresh attempt solves; fresh-attempt passes there | 5; 10 of 51 distinct runs (continue/reset: 0 passes) | "Continue vs full restart" |

## STOPGRID (added Dec 2; `results/stopgrid/REPORT.md`, `python -m policies.stopgrid`)

Pre-registered in `docs/STOPGRID_PLAN.md` (analysis code committed Nov 30, before the data). The 24 SWE-bench Pro dev tasks, base run only, 30-step cap, held-out grade after every step, one run per task.

| Fact | Value | Source |
|---|---|---|
| STOPGRID run | 466 calls, $0.54; 24 of 24 tasks complete | `spend/ledger.jsonl` (run_id stopgrid-*); PR #50 |
| Pre-registered outcome | B: "done" isn't visible in the agent's signals; its own submit is the best stop available | "Decision (pre-registered)" |
| Pass bar for the leave-one-task-out rule | success lower bound ≥ -0.042 and capture ≥ 0.25 | `docs/STOPGRID_PLAN.md`; `policies/stopgrid.py` |
| Tasks solved at some step / solved when the plain agent ends / solved then broken | 17 / 17 / 0 (of 24) | "When tasks are solved" |
| Share of spend after the first solved step (solved tasks) | 0.380 (38%) | "When tasks are solved" |
| Plain agent: success, cost per task | 0.708, $0.0223 | "Stopping rules vs plain agent" |
| Oracle stop (first solved step): success, cost per task | 0.708, $0.0161 | "Stopping rules vs plain agent" |
| Perfect verifier: success, cost per task; saving | 0.708, $0.0104; 54% of spend | "Stopping rules vs plain agent"; "Decision" |
| Rule chosen leave-one-task-out vs plain agent | success -0.042 [-0.125, +0.000]; saving $0.0005 per task; capture 0.084 (report: 0.08, 8%) | "Decision (pre-registered)" |
| Stopping POMDP (leave-one-task-out), λ = 10, vs plain agent | success -0.125 [-0.250, +0.000]; capture 0.835 | "Stopping rules vs plain agent" |
| Reward at λ = 10: plain agent / stopping POMDP / perfect verifier | 0.485 / 0.412 / 0.605 | "Reward by λ" |
| Any of the 9 fixed rules passes the bar | no | "Decision (pre-registered)" |
| Success change of every runnable stopping policy vs the plain agent | all lose: 9 fixed rules -0.042 to -0.458; leave-one-task-out rule -0.042; stopping POMDP -0.125 (so none gets the oracle's saving without losing success) | `results/stopgrid/results.json` `rules`, `primary_loto_rule`, `pomdp_at_lam_main` (checked Dec 3) |
| Which stopping policies beat the plain agent's reward, by λ (excluding oracle, perfect verifier, hindsight) | none at λ = 0, 1, 3, 10; at λ = 30 the stopping POMDP and 6 of 9 fixed rules; at λ = 100 all 9 fixed rules, the leave-one-task-out rule and the POMDP | `results/stopgrid/results.json` `lambda_sweep` (checked Dec 3) |
| Oracle stop saving vs plain agent | $0.0062 per task (0.0223 − 0.0161); capture 1.00 by definition | "Stopping rules vs plain agent" |
| Stopping POMDP (leave-one-task-out), λ = 10: saving | $0.0052 per task; capture 0.835 (0.8348 in results.json, so report 0.83, 83%; Dec 7: was printed 0.84 by rounding 0.835) | "Stopping rules vs plain agent" table, `results/stopgrid/results.json` `pomdp_at_lam_main.capture` |
| Stop when visible tests pass, k = 0 | success -0.458 [-0.667, -0.250]; saving $0.0159 per task; capture 2.536 (report: 2.54) | "Stopping rules vs plain agent" table |
| Reward at λ = 10: rule chosen leave-one-task-out / oracle stop (first solved) | 0.449 / 0.548 | "Reward by λ" |

## Added Dec 3 for the team's IEEE draft (reviewer's estimand and baseline fixes)

| Fact | Value | Source |
|---|---|---|
| continue − restart, not done, 10 steps each, as rounded in the text | 0.20 (from +0.202) | structure §1 Summary (row above) |
| λ = 10 in dollars | at most $0.10 per extra expected solve (= $1/λ) | cost_frontier "Units of lambda" |
| Agent's own stop (accept-submit) − always-continue, reward at λ = 10 (dev) | SWE-rebench +0.010 (0.684 − 0.674); Pro 4k -0.031 (0.372 − 0.403); Pro 32k +0.013 (0.654 − 0.641) | computed from `results/cost_frontier/REPORT.md` §4 λ = 10 rows; SWE-rebench matches voi "Headline" accept-submit +0.010 |
| Pro 4k: why the agent's own stop loses | its 4 early-exit stops (see accept-submit section) | cost_frontier §4 last paragraph |

## Citations (abstracts opened Nov 30)

| Key | Citation | Checked |
|---|---|---|
| srinivasan2026 | Srinivasan, Li, Menzies, Assunção. Continue or Restart? The Limits of Early Failure Prediction in Coding Agents. arXiv:2610.35971, Oct 2026 | abstract |
| cim2026 | Cim, Topcu, Kandemir. Termination Lag: Coding Agents Solve Early but Stop Late. arXiv:2611.14960, Nov 2026 | abstract |
| wang2026 | Wang, Lyu, He, Yang, Zhong, Harel, Lo. Fail-Fast, Restart-Smart: Early Failure Prediction and Restart for SWE Agentic Tasks. arXiv:2608.03222, Aug 2026 | abstract |
| li2026 | Li, Duan, Zhu, Lu, Shen, Yuan, Xu. From Uncertainty to Action: Learning to Steer LLM Agents. arXiv:2610.09115, Oct 2026 | abstract |
| xu2026 | Xu, Yang, Wu, Zhang, Zhu, Li, Zhang, Ji. Same Winners, Different Success Rates: Evaluating How LLM Agents Recover from Failures. arXiv:2609.34215, Sep 2026 | abstract |
| kochenderfer2022 | Kochenderfer, Wheeler, Wray. Algorithms for Decision Making. MIT Press, 2022 | cited in proposal |

Added Nov 30 for report v2. Titles, IDs and the summarized claims come from the team's brief, which says they were verified on Nov 30; Claude did not reopen them (no network use for this draft). Only first authors are known here, so the bibliography uses "et al."; the team should complete the author lists from arXiv before submitting.

| Key | Citation | Claim used in the report | Checked |
|---|---|---|---|
| jin2026 | Jin et al. Which Failure Does an Intervention Repair? When Agent Interventions Help, and Where Self-Evolving Skills Stall. arXiv:2611.29290, 2026 | cross-repeat oracle (choose on one repeat, score on the other two); part of the in-sample oracle's gap attributed to selection on noise. Cited for our cross-fit method | abstract + full text checked Nov 30 (citation-check agent) |
| jain2026 | Jain, Vedam. Monitor Accuracy Isn't the Answer: A Decision-Value Framework for Evaluating AI Agent Restart Monitors. arXiv:2610.36544, 2026 | restart gain G = (1−q)τp − qφ(1−p) and a perfect-alarm ceiling, reported as plug-in diagnostics, not statistically validated upper bounds; their data has no paired state-conditioned intervention outcomes | abstract + full text checked Nov 30 (citation-check agent) |
| zhang2026 | Zhang et al. Calibration Is Not Control: Intervention Value for LLM-Agent Oversight. arXiv:2606.21399, 2026 | branch continuation and every alternative from the same prefix, 7–8B agents, ALFWorld / ScienceWorld / GSM8K / HotpotQA; gains depend on intervention value; realized oracle inflates absolute regret (E[max] ≥ max E) | abstract + full text checked Nov 30 (citation-check agent) |
| yang2026 | Yang et al. Done, But Still Working: Anytime Evaluation of When Coding Agents Should Stop. arXiv:2611.22901, 2026 | hindsight bound: stopping at a passing self-test saves at most 25% of cost (mini-SWE-agent) and 57% (SWE-agent); not an oracle | abstract + full text checked Nov 30 (citation-check agent) |
| liang2026 | Liang et al. StopLoss: Teaching Agents to Predict Failure and Stop Early. arXiv:2610.25525, 2026 | trains agents to predict failure and stop early | abstract + full text checked Nov 30 (citation-check agent) |
| vasudev2026 | Vasudev et al. Accurate Failure Prediction in Agents Does Not Imply Effective Failure Prevention. arXiv:2602.03338, 2026 | intervention helps only when p > d/(r+d) | abstract + full text checked Nov 30 (citation-check agent) |
| desabbata2024 | De Sabbata et al. Rational Metareasoning for Large Language Models. arXiv:2410.05563, 2024 | value-of-computation framing | abstract + full text checked Nov 30 (citation-check agent) |
| (not cited) | Chen, arXiv:2607.03436 | do not cite for oracle inflation (it argues the opposite) | abstract + full text checked Nov 30 (citation-check agent) |

## Simulated noisy verifier (added Dec 3; exploratory, post-hoc; `results/verifier_sim/REPORT.md`, `python -m policies.verifier_sim`)

STOPGRID data, λ = 10, vs the plain agent; verifier errors independent across calls; stops at the first "done".

| Fact | Value | Source |
|---|---|---|
| Largest per-call false-positive rate at which a free verifier (TPR 1) still beats the agent's own stop | every step 0.0113 (report: about 1%); every 5 steps 0.0470 (report: about 5%) | "Largest false-positive rate" table |
| Perfect free verifier, every step / every 5 steps: reward gain | +0.062 [+0.041, +0.085] / +0.043 [+0.028, +0.057] | grid, k = 1 and k = 5, TPR 1.0, FPR 0.0 |
| Perfect verifier: break-even price per call, in mean agent steps | 0.42 (every step); 1.33 (every 5 steps) | grid, break-even column |
| Perfect verifier every 5 steps, each call priced at one mean agent step: reward gain | +0.010 | grid, last column |
| Mean agent cost per step | $0.00115 | header |
| Per-step false-positive rate of the current signals | visible tests pass 0.595; last check passed 0.233; both 0.128 (13% to 60%, rounded) | "current signals" table |

## Added Dec 3 (NeurIPS restructure)

| Fact | Value | Source |
|---|---|---|
| STOPGRID reward at λ = 10, stop when visible tests pass (k = 0) | 0.185 | `results/stopgrid/results.json` lambda_sweep["10.0"]["rule visible-pass (k=0)"] |
| Stopping threshold: c is always-continue's mean remaining cost to the end (not one segment); real threshold is at least p* | see p* row above | `results/voi/REPORT.md` §4 "The stopping threshold" |
| STOPGRID run setup | 32,768-token output limit, 6 CPUs (same as Pro 32k), 30-step cap, base run only | `runs/swepro-stopgrid/*` records: 24 × "max_output_tokens": 32768, "cpus": 6; `docs/STOPGRID_PLAN.md` step 6 |
| STOPGRID vs main Pro 32k run, same 24 tasks and setup | plain agent solves 17 vs 22 (0.708 vs 0.917); all 5 differing tasks solved in the main run and failed in STOPGRID, none the other way (two-sided sign test p ≈ 0.06); the 5 STOPGRID failures are ordinary (4 submitted a wrong or incomplete fix, 1 hit the 30-step cap with 9 of 11 target tests passing), not crashes. Cause not established. Dec 4 code check: held-out grades are computed after the run on stored snapshots and visible tests on a copy (harness/run.py branches(), harness/grade.py _pytest_in_copy), so the agent never sees them; the only structural difference is 1-step segments (format-error counter resets; no run ended on format errors). Most likely run-to-run variation at temperature 1 | Dec 3 check: `runs/swepro-stopgrid/*/outcomes.jsonl` last row vs `results/swepro2/results.json` baselines accept-submit / always-continue per_task success_fixed |

## Reproducibility appendix and always-continue semantics (added Dec 4; checked by a subagent against code and run records, main session re-read harness/actions.py, policies/baselines.py, policies/progress.py)

| Fact | Value | Source |
|---|---|---|
| mini-SWE-agent version | 2.4.6 | every `runs/*/*/manifest.json` key `mini_swe_agent`; `README.md` line 73 |
| Bootstrap seed (all analyses) | 238 (2,000 resamples, percentile interval) | `policies/pomdp.py` lines 343–369; `N_BOOT, SEED = 2000, 238` in `policies/headroom.py`, `voi.py`, `structure.py`, `stopgrid.py`, `deepswe.py`, `false_acceptance.py` |
| SWE-rebench candidate tasks | 58 in `benchmark/issues.toml` (14 on Nov 10, 44 added Nov 12) | `benchmark/issues.toml` |
| SWE-rebench split rule for the 44 Nov 12 additions | held out iff SHA-256(id) mod 3 = 0 (all 44 match) | `benchmark/select_issues.py` lines 56–57; `benchmark/issues.toml` lines 31–32 |
| SWE-rebench selection rule | fix touches ≥ 2 files and 20–250 changed lines; 1–40 FAIL_TO_PASS; pip-only install; light dependencies | `benchmark/select_issues.py` lines 25–53; `benchmark/issues.toml` lines 2–5 |
| STOPGRID stopping POMDP belief grid | 201 points; add-0.5 smoothing | `policies/stopgrid.py` lines 41–42 |
| Progress-POMDP observation alphabet | 18 = momentum (3) × last check (3) × submitted (2), modeled as independent given the state | `policies/progress.py` lines 41–44, 179–183 |
| Status-POMDP observation alphabet | 6 = submitted (2) × visible (pass, fail, no tests) | `policies/pomdp.py` lines 63–65 |
| Looping at decision points | 0 of 42 / 17 / 45 / 46 / 9 / 39 points (SWE-rebench dev / held-out / Pro 4k / Pro 32k / Pro held-out / DeepSWE). Idle: 0 / 0 / 11 / 8 / 1 / 3 | `results/progress/*/results.json` `obs_by_state.momentum`; recomputed with `policies.progress.signals()` |
| SWE-rebench attrition | 58 → 23 failed validation → 2 excluded after the hand-check → 24 dev + 9 held-out | `benchmark/issues_build.json` (`valid`); `benchmark/issues.toml` (`exclude`) |
| SWE-bench Pro source | 29 of the 51 tasks in Scale's Hard split of SWE-bench Pro V2 (30 picked, 1 dropped for arm64) | `docs/RESULTS_DRAFT_NOV29.md` line 20; `benchmark/swepro/README.md` lines 3–5 |
| SWE-rebench release months | 2026_02 and 2026_03 | `benchmark/issues.py` lines 7–8 |
| SWE-rebench at most 40 FAIL_TO_PASS tests | 40 | `benchmark/select_issues.py` line 53 |
| STOPGRID leave-one-task-out selection | trains on the other 23 tasks; one lost task = 1/23 = 0.043 > 0.042, so the agent's own stop was chosen in 23 of 24 folds (check-passed k = 5 in the vuls-e1fab805 fold) | `policies/stopgrid.py` lines 148–172; `results/stopgrid/results.json` `primary_loto_rule.chosen_per_task` |
| STOPGRID fixed-rule delays | k ∈ {0, 2, 5}; fires after k + 1 consecutive steps | `policies/stopgrid.py` lines 34–35, 118–124 |
| Output cap by run | 4,096: SWE-rebench dev and held-out, Pro 4k. 32,768: Pro 32k, Pro held-out, STOPGRID, DeepSWE (set by `--max-output-tokens`, config files read 4096) | manifests `config.worker.max_output_tokens`; `harness/swepro.py` lines 382–383 |
| DeepSWE CPUs | 4 | DeepSWE manifests `config.deepswe.cpus`; `harness/config/pilot.toml` line 154 |
| Continue after a submission ends at the agent's next submission | last-point continue branches ending in a resubmission before step 30: 66 of 72 (SWE-rebench dev), 54 of 72 (Pro 4k), 59 of 72 (Pro 32k) | `runs/*/outcomes.jsonl` continue rows at each task's last decision point (`exit_status`, `steps_taken`) |
| Reference fix passes and original files fail the hidden tests, every task | true on every task of all three benchmarks (validation step) | `benchmark/swepro/README.md` "Validity"; `benchmark/deepswe/README.md` (oracle.sh); `benchmark/issues.py` validate |
| SWE-rebench visible-test fallback | first three PASS_TO_PASS test files when the test patch touches no existing test file | `benchmark/issues.py` lines 107–109 |
| Done-detection AUC, visible tests alone, with 95% intervals (ROC figure `fig:roc`, Appendix C; added Dec 7) | SWE-rebench 0.43 [0.24, 0.64]; Pro 4k 0.36 [0.16, 0.60]; Pro 32k 0.42 [0.25, 0.60] (exact 0.4325 / 0.3611 / 0.4250) | `results/voi/results.json` `detect.done.fixed["visible tests pass"]`; per-point scores `results/voi/roc_points.json` (`python -m policies.voi_roc`) |
| Stopping threshold inputs (dev, unsubmitted points): s_N and c̄ | s_N 0.22 / 0.43 / 0.80; c̄ $0.0075 / $0.0099 / $0.0190 (SWE-rebench / Pro 4k / Pro 32k); reproduces p* 0.66 / 0.77 / 0.76 at λ = 10 | `results/voi/REPORT.md` §4 "The stopping threshold" |
| Best runnable stop policy by name, λ = 10 dev (in sample); FQI | accept-submit (SWE-rebench), stopNB-seg two-state (Pro 4k, Pro 32k); fqi-stop / fqi-full never the best runnable policy on any dev set at λ = 10 (fqi-stop −0.016 is above both POMDPs on SWE-rebench, below them on Pro) | `results/voi/REPORT.md` alternative-formulations table |
| Pro 4k early exits and the agent's own stop | 4 early-exit points on swepro-hard; accept-submit (stops there) success 0.542 / $0.0170 vs continuing at early exits 0.597 / $0.0185 | `results/cost_frontier/REPORT.md` (accept-submit paragraph after the POMDP rows) |
| Number of runnable policies the best-runnable choice is made from | about 20 (baselines, both POMDPs exact/QMDP, progress variants, 6 alternative formulations), picked in-sample | `results/voi/REPORT.md` "Best observable policy per action set" |
