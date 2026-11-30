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
| SWE-bench Pro held-out: every policy | 0.800 | `results/progress/swepro-heldout/REPORT.md` |

Cross-fit headroom, decomposition and cost frontier: to be added from `analysis/headroom` and `analysis/cost-frontier` once they're reviewed.

## Citations (abstracts opened Nov 30)

| Key | Citation | Checked |
|---|---|---|
| srinivasan2026 | Srinivasan, Li, Menzies, Assunção. Continue or Restart? The Limits of Early Failure Prediction in Coding Agents. arXiv:2610.35971, Oct 2026 | abstract |
| cim2026 | Cim, Topcu, Kandemir. Termination Lag: Coding Agents Solve Early but Stop Late. arXiv:2611.14960, Nov 2026 | abstract |
| wang2026 | Wang, Lyu, He, Yang, Zhong, Harel, Lo. Fail-Fast, Restart-Smart: Early Failure Prediction and Restart for SWE Agentic Tasks. arXiv:2608.03222, Aug 2026 | abstract |
| li2026 | Li, Duan, Zhu, Lu, Shen, Yuan, Xu. From Uncertainty to Action: Learning to Steer LLM Agents. arXiv:2610.09115, Oct 2026 | abstract |
| xu2026 | Xu, Yang, Wu, Zhang, Zhu, Li, Zhang, Ji. Same Winners, Different Success Rates: Evaluating How LLM Agents Recover from Failures. arXiv:2609.34215, Sep 2026 | abstract |
| kochenderfer2022 | Kochenderfer, Wheeler, Wray. Algorithms for Decision Making. MIT Press, 2022 | cited in proposal |
