# Final report fact sheet

The single authority for every number, date and citation in `final_report.tex`. Add a fact here, with its source, before using it in the report. `python3 docs/final_report/check_facts.py` fails if the report contains a number that isn't listed here.

Format: one fact per row. The **Value** column holds the exact string used in the report.

## Data and cost

| Fact | Value | Source |
|---|---|---|
| Total logged spend, all stages (Nov 30) | $19.97 | `spend/ledger.jsonl` (sum of `cost_usd`) |
| Logged calls (ledger rows, Nov 30) | 21,597 | `spend/ledger.jsonl` |
| Team spend cap | $30 | `harness/config/pilot.toml` `max_total_cost_usd` |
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
| SWE-rebench held-out: same | 13 of 17 (0.765) / 6 of 9 (0.667) | headroom §5 |
| SWE-bench Pro 4k: same | 14 of 45 (0.311) / 6 of 24 (0.250) | headroom §5 |
| SWE-bench Pro 32k: same | 4 of 46 (0.087) / 1 of 24 (0.042) | headroom §5 |
| SWE-bench Pro held-out: same | 1 of 9 (0.111) / 1 of 5 (0.200) | headroom §5 |

## Reward where cost matters (`results/cost_frontier/REPORT.md` §4; reward = success − λ·$; paired 95% interval vs the best baseline)

| Fact | Value | Source |
|---|---|---|
| λ grid of the table | 0, 10, 30, 100, 300 | cost_frontier §4 |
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
| Fig. state × action (SWE-bench Pro 32k): continue best or tied | done, partial, broken; not in none (restart_full 0.57 vs continue 0.52, n = 7) | `results/progress/swepro-hard2/results.json` (`success_by_state`, `n_by_state`) |
| Fig. state × action: decision points per state | done 30, partial 8, none 7, broken 1 | same |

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

## Citations (abstracts opened Nov 30)

| Key | Citation | Checked |
|---|---|---|
| srinivasan2026 | Srinivasan, Li, Menzies, Assunção. Continue or Restart? The Limits of Early Failure Prediction in Coding Agents. arXiv:2610.35971, Oct 2026 | abstract |
| cim2026 | Cim, Topcu, Kandemir. Termination Lag: Coding Agents Solve Early but Stop Late. arXiv:2611.14960, Nov 2026 | abstract |
| wang2026 | Wang, Lyu, He, Yang, Zhong, Harel, Lo. Fail-Fast, Restart-Smart: Early Failure Prediction and Restart for SWE Agentic Tasks. arXiv:2608.03222, Aug 2026 | abstract |
| li2026 | Li, Duan, Zhu, Lu, Shen, Yuan, Xu. From Uncertainty to Action: Learning to Steer LLM Agents. arXiv:2610.09115, Oct 2026 | abstract |
| xu2026 | Xu, Yang, Wu, Zhang, Zhu, Li, Zhang, Ji. Same Winners, Different Success Rates: Evaluating How LLM Agents Recover from Failures. arXiv:2609.34215, Sep 2026 | abstract |
| kochenderfer2022 | Kochenderfer, Wheeler, Wray. Algorithms for Decision Making. MIT Press, 2022 | cited in proposal |
