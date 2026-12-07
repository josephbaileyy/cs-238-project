# CS 238 Project: Recovery Strategies for Coding Agents

AA228/CS238 (Decision Making under Uncertainty), Fall 2026. Team: Andres Garcia, Joseph Bailey, Mohammed Uddin.

**Question:** when a coding agent stalls, should it continue, reset its context, roll back to a checkpoint, restart from scratch, or stop? And how should it decide when compute has a cost? We model the choice as a POMDP. At each decision point we branch every action from the same checkpoint and grade each branch on held-out tests.

**Start here:** [`docs/CONCLUSIONS.md`](docs/CONCLUSIONS.md) has the conclusions and what's left, in one page.

This README is the single handoff doc. Update it at each milestone. Older handoffs (`docs/HANDOFF_NOV10.md`, `NOV20`, `NOV25`) are kept as dated records.

## Current state (Nov 30)

- **Headline:** knowing the agent's hidden state is worth ≈0 for choosing a recovery action, but real value for deciding when to stop, and the signals a controller can see barely detect "already done". See `docs/CONCLUSIONS.md`.
- **Data collection: finished and frozen (Dec 2).** The recovery study, Andres's DeepSWE collection (20 harder tasks, 60-step cap; `runs/deepswe-full/`, `docs/RESULTS_DRAFT_NOV29.md` §4b) and the pre-registered STOPGRID run (`docs/STOPGRID_PLAN.md`; `runs/swepro-stopgrid/`, `results/stopgrid/`; outcome B: "done" isn't visible, the agent's own submit is the best stop). Spend is **$60.52** (`spend/ledger.jsonl`) under the $100 cap Andres approved.
- **Analyses** (all offline, each `python -m policies.<name>` → `results/<name>/`):

  | Module | Question |
  |---|---|
  | `headroom` | in-sample vs cross-fit oracle; all-fail share |
  | `cost_frontier` | success vs $ frontier, termination lag, stop rules, λ up to 300 |
  | `voi` | bound on any policy; value of perfect state info for recovery vs stopping; detectability of "done"; 6 alternative POMDP formulations |
  | `structure` | actions at equal step budget (work preservation), harm from a solved state, 4k vs 32k, rescue rate |
  | `false_acceptance` | pre-registered (`docs/FALSE_ACCEPTANCE_PLAN.md`) penalty for accepting a wrong fix plus a flag action; negative |
  | `progress`, `report_nov25`, `heldout_eval` | the two fitted POMDPs vs baselines |
  | `stopgrid` | step-by-step stopping (pre-registered in `docs/STOPGRID_PLAN.md`); outcome B |
  | `verifier_sim` | exploratory, post-hoc (Dec 3): a simulated noisy verifier on the STOPGRID data; a free one needs ≤1.1% false positives per call to beat the agent's own stop at λ = 10 |
  | `deepswe` | headroom, value of information, detection and equal-budget comparison on DeepSWE (`results/deepswe/analysis/`); kept apart from the five datasets above |

- **Final report:** `docs/final_report/final_report.tex`, NeurIPS 2026 template (preprint option). Body (incl. Contributions and AI Disclosure) is 6 pages, the course maximum; references and Appendices A–C follow (A Methods, B Recovery, C Stopping, regrouped Dec 7 to follow the body, then shortened. The EVPI paragraph and the stopping-gains table, which repeated Table 2, are gone, and the paper is 10 pages). Title: "Knowing When to Stop: Supervising a Coding Agent as a POMDP". State on Dec 5: everything is on `main` (the only branch; the paper branches and PRs #52–#55 were folded in by fast-forward, and Mohammed's separate Dec 2 draft in `paper/` is kept as the tag `archive/neurips-paper`). Dec 5 changes: Mohammed's caption/float/numbering pass (904e9f6), then a paragraph-by-paragraph prose pass on the abstract through Limitations (8ede097, 46df092, 491d869, dab6d35): the hidden state is called "progress" throughout, the oracles are defined in section 2, the λ = 10 choice is justified in section 2, the stopping threshold is simplified to p* = 1 − λc̄/s_N, and Limitations adds the cheap-agent caveat. Dec 6: Mohammed rewrote the appendices, captions and Contributions and corrected overstated claims (f8864ea, 0bc96ac). Then, after Andres's review: a paragraph at the start of Results says why DeepSWE appears only in the recovery results (at λ = 10 a DeepSWE run costs more than a solve, so its p* is below zero and stopping at once wins); the oracles are renamed hindsight (was in-sample) and fresh-repeat (was cross-fit) and re-explained in section 2; all four figures share one style (Times, 7–7.5 pt, one palette, the text's names); Figure 3 adds the fresh-repeat oracle's cost curve (`python -m policies.fresh_frontier` → `results/cost_frontier/fresh_frontier.json`), and 3.1 says that removing luck erases most of the oracle's success gain at λ = 0 but not its compute saving. Every table was then reworked: Table 2 has datasets as columns with intervals below each gain, and Table 1, the 3.3 threshold table and Tables A.1–A.3 and C.1 have plainer headers, the text's dataset and oracle names, and captions that state the takeaway (the free-compute success table now gives DeepSWE's all-fail points, 16 of 39). Dec 7: an appendix ROC figure shows the done-detection ROC curves behind 3.3's AUCs (`python -m policies.voi_roc` → `results/voi/roc_points.json`), so 3.3 gives the AUCs without intervals. An appendix figure plots success against cost for every stopping rule in the step-by-step run, with the line of equal reward at λ = 10 (`fig_stopgrid` checks every point and step-by-step table cell against `results/stopgrid/results.json`; that check caught the table's POMDP share, now 0.83, not 0.84). The paper is 11 pages and the body ends about 5 lines before the bottom of page 6. The body ends on page 6 with little slack, so any addition needs a matching cut. Before Dec 5 the paper went through six rounds of fresh Grok reviews (3 course-rubric reads, 1 readability, 1 AI-writing, 1 NeurIPS) plus a code-fidelity check; records in `~/codex-reports/cs238-paper/reads-2026120*`. Rerun a fresh round with `~/codex-reports/cs238-paper/fresh-round.sh <dir-name>` (it anonymizes the PDF and refuses to send it if author names remain). Last round (Dec 4, before the Dec 5 rewrite): course reads 100–112/120; NeurIPS read is a reject (needs a second agent, more tasks, recorded task splits), which text edits cannot fix. The text is AI-written; the Dec 5 pass rewrote it paragraph by paragraph with a team member's edits, but it is still not a full human rewrite. Floats were placed on Dec 5 (904e9f6), before that pass; check them again after any further rewrite, since every page break moves. Every number goes in `FACTS.md` first; `check_facts.py` enforces that. Before every commit and before submitting, `python3 docs/final_report/presubmit.py` must pass (body 4–6 pages, abstract ≤ 200 words, facts, watermark). Figures: `$PY docs/final_report/make_figures.py` writes `figures/*_simple.pdf`, reads print widths from the `\figfull`/`\fignarrow`/`\figapp` macros and fails if a figure would be scaled in the paper or any text would print outside 7–7.5 pt; Figure 1 is TikZ in `figures/timeline.tex`. Build: `cd docs/final_report && latexmk -pdf final_report.tex`. Open team items: the three unrecorded task-selection rules (Appendix A, Tasks), the AI Disclosure (it says the paper's production was the team's, but Claude drafted and edited much of the text), whether the project extends other research or classes (course rule), a public code link, the watermark decision, and deleting the stale `figures/{frontier,headroom,state_action}.{pdf,png}`.
- **Frozen held-out report:** `results/heldout` predates the Nov 29 visible-tests fix (adf1873) and is kept as committed on purpose: it is the frozen-policy evaluation run once on Nov 24. Every other report runs on current code.
- **Next deadlines:** final report **Fri Dec 4**, peer review **Fri Dec 11** (5 p.m. Pacific; confirm on Gradescope).

### Headline numbers (held-out success at λ = 0)

| Dataset | Tasks | Always-continue | Oracle (in-sample, upper bound) | Source |
|---|---:|---:|---:|---|
| SWE-rebench dev (Nov 25) | 24 | 0.792 | 0.819 | `results/progress/nov25-dev/REPORT.md` |
| SWE-bench Pro dev, 4k output cap | 24 | 0.597 | 0.681 | `results/progress/swepro-hard/REPORT.md` |
| SWE-bench Pro dev, 32k output cap | 24 | 0.917 | 0.931 | `results/progress/swepro-hard2/REPORT.md` |

The oracle here picks each decision point's best action using the same outcomes it is scored on, so it overstates the headroom. See `results/headroom/REPORT.md` for the cross-fit version.

Held-out sets:
- **SWE-rebench held-out (9 tasks):** every simple baseline solves 1 of 9; fixed restart_full reaches 0.259 (`results/heldout/REPORT.md`).
- **SWE-bench Pro held-out (5 tasks):** every policy scores 0.800 except fixed restart_full (0.733) (`results/progress/swepro-heldout/REPORT.md`).

## Closest prior work (abstracts checked Nov 30)

These change what we can claim:

- **Srinivasan et al., "Continue or Restart? The Limits of Early Failure Prediction in Coding Agents"** ([arXiv:2610.35971](https://arxiv.org/abs/2610.35971), Oct 26, 2026). Uses 147,002 traces. Uninterrupted continuation beats restart policies on solve rate and token cost in all four settings at a 75k-token cap. Within-task failure prediction is at chance (AUC ≈ 0.50); the small restart gains come from between-task allocation. Our "continue wins" result is a small replication of this.
- **Cim et al., "Termination Lag: Coding Agents Solve Early but Stop Late"** ([arXiv:2611.14960](https://arxiv.org/abs/2611.14960), Nov 11, 2026). In successful runs, post-solution steps are a median 35–60% of the steps. Later edits undo a correct fix in 1–8% of cases. The paper measures this but tests no stopping policy.
- **Wang et al., "Fail-Fast, Restart-Smart"** ([arXiv:2608.03222](https://arxiv.org/abs/2608.03222)). A 0.6B failure monitor plus warm restart: Qwen3.6-27B goes from 66.6% to 71.8% on SWE-bench Verified. It does not compare against plain continuation at a matched budget.

**What we have that they don't:** every action is branched from the same checkpoint (3 repeats) and graded on held-out tests. That gives a counterfactual action-value table and an oracle upper bound for *any* recovery policy, not just for a predictor.

The earlier related-work list (Nov 2) is in [Related work (Nov 2)](#related-work-nov-2) below.

## How the benchmark changed

| When | Benchmark | Outcome |
|---|---|---|
| Nov 2–10 | RefactorBench (16 tasks, requests + flask) | Too easy: 55 of 60 runs submitted before the first decision point (`runs/stage1/`) |
| Nov 10 | Combined RefactorBench tasks | Still too easy: 2 of 9 runs unsolved (`runs/probe-combined/`) |
| Nov 10–25 | SWE-rebench issues, Feb–Mar 2026 (24 dev + 9 held-out) | 13 of 24 probe runs unsolved. Pyjanitor and wtforms were dropped for overly strict tests (`docs/HANDCHECK_NOV10.md`). On Nov 26 Andres found many remaining failures were strict or ambiguous tests. |
| Nov 27–29 | SWE-bench Pro, human-verified (24 dev + 5 held-out, Docker) | Grading checked against the reference fixes (`results/swepro/NOTES.md`). The 4k output cap caused truncation failures, so the dev set was recollected at 32k. |
| Nov 29 | DeepSWE trial (3 tasks) | Haiku 5.5 and Sonnet 5.5 each solve 2 of 3 (`benchmark/deepswe/`, `results/deepswe/`). Not adopted. |

## Reproduce (no model calls)

```sh
uv venv -p 3.12 ~/.cache/cs238/venvs/harness
VIRTUAL_ENV=~/.cache/cs238/venvs/harness uv pip install mini-swe-agent==2.4.6 pytest==8.3.5
PY=~/.cache/cs238/venvs/harness/bin/python

$PY -m pytest -q harness/tests policies/tests docs/final_report --ignore=harness/tests/test_docker.py   # Dec 3 on macOS: 174 passed, 26 skipped (skips need Linux bubblewrap)
$PY -m policies.report_nov25                    # status-update POMDP vs baselines -> results/nov25/ (see the report header for the swepro variants)
$PY -m policies.heldout_eval                    # frozen-policy held-out evaluation
$PY -m policies.headroom                        # cross-fit oracle, decomposition, failure causes -> results/headroom/
$PY -m policies.cost_frontier                   # frontier, termination lag, stop rule -> results/cost_frontier/
$PY docs/final_report/make_figures.py         # final-report figures from the results.json files
```

Exact commands for every generated report (Nov 30; the progress reports must exist before headroom and cost_frontier run):

```sh
$PY -m policies.progress --runs 'runs/stage2-issues/stage2-issues-*' --supplements runs/stage2-restart-full --out results/progress/nov25-dev --title "SWE-rebench dev (Nov 25)"
$PY -m policies.progress --runs 'runs/stage2-issues/stage2-issues-*' --supplements runs/stage2-restart-full --test 'runs/heldout-issues/heldout-issues-*' --out results/progress/nov25-heldout --title "SWE-rebench held-out (Nov 25), fitted on dev"
$PY -m policies.progress --runs 'runs/swepro-hard/*' --supplements '' --out results/progress/swepro-hard --title "SWE-bench Pro, old batch (4k output, 2 CPUs)"
$PY -m policies.progress --runs 'runs/swepro-hard2/*' --supplements '' --out results/progress/swepro-hard2 --title "SWE-bench Pro, new batch (32k output, 6 CPUs)"
$PY -m policies.progress --runs 'runs/swepro-hard2/*' --supplements '' --test 'runs/swepro-heldout/*' --out results/progress/swepro-heldout --title "SWE-bench Pro held-out, fitted on the new batch"
$PY -m policies.heldout_eval --runs runs/swepro-heldout --dev 'runs/swepro-hard2/*' --supplements '' --out results/swepro2/heldout
$PY -m policies.headroom
$PY -m policies.cost_frontier
$PY -m policies.report_nov25
$PY -m policies.report_nov25 --runs 'runs/swepro-hard/*' --supplements '' --out results/swepro --title "SWE-bench Pro hard (Nov 28)" --data "24 SWE-bench Pro dev tasks" --notes results/swepro/NOTES.md
$PY -m policies.report_nov25 --runs 'runs/swepro-hard2/*' --supplements '' --out results/swepro2 --title "SWE-bench Pro hard tasks, 32k output and 6 CPUs (Nov 29)" --data "24 SWE-bench Pro dev tasks, Haiku 5.5, 32,768 output tokens, 6 CPUs" --notes results/swepro/NOTES.md
# $PY -m policies.heldout_eval   # don't rerun: results/heldout is the frozen Nov 24 evaluation
```

Every report states the exact run glob it used in its header. Collection commands (these spend money) are in `harness/README.md`.

## Repo layout

| Path | What it is |
|---|---|
| `proposal/proposal.pdf` | Submitted project proposal (Oct 23) |
| `docs/status_update/` | Submitted status update (Nov 13), LaTeX + PDF |
| `docs/final_report/` | Final report: team draft (AI-edited Dec 3, rewrite before submitting), fact sheet, fact check, presubmit, figures (Dec 4) |
| `docs/HANDOFF_*.md`, `docs/HANDCHECK_NOV10.md` | Dated handoffs and the Nov 10 hand-check |
| `docs/PROJECT_PACKET.md`, `docs/DECISION_MEMO.md`, `docs/CS238_Teammate_Brief.pdf` | Early team brief and project choice (October) |
| `pilot/` | Frozen exploratory pilot (synthetic fixtures). Don't edit: its records fingerprint the original code. |
| `benchmark/` | RefactorBench subset, SWE-rebench issues (`issues*`), SWE-bench Pro (`swepro/`), DeepSWE trial scripts (`deepswe/`) |
| `harness/` | Recovery-branch harness on mini-SWE-agent: sandbox, checkpoints, actions, spend ledger, grading, Docker port for SWE-bench Pro |
| `runs/` | All collected run data, one folder per stage |
| `results/` | Generated reports and figures (`nov25`, `heldout`, `swepro`, `swepro2`, `progress`, `deepswe`) |
| `policies/` | Baselines, offline evaluator, fitted POMDP (`pomdp.py`), progress-state POMDP (`progress.py`) |
| `spend/ledger.jsonl` | Cumulative spend ledger; every paid call is appended and committed |
| `research/` | October literature review |

## Decisions already made

- **Worker:** Claude Haiku 5.5 at temperature 1, the only temperature it accepts. The cloud workspace can reach only Anthropic's API.
- **Schedule:** 30-step cap, decision points at steps 10 and 20 plus every submit or exit attempt, 10-step branches, 3 repeats.
- **Extra arm:** restart_full, which restarts with the remaining step budget (#30).
- **One recovery per run.** Reward = held-out success − λ·cost; λ is swept rather than fixed.
- **Actions:** continue (same files and history), reset_context (files kept, fresh history with task + diff + visible test output), rollback (previous checkpoint; equals restart at the first point), restart (original files), stop (grade the current state).
- **Primary stop baseline:** stop when the agent has submitted *and* the visible tests pass (Nov 3).
- **Dropped tasks:** tasks with broken or overly strict tests are dropped and the drops are disclosed (Nov 11).
- **Held-out sets are evaluated once,** with policies frozen after fitting on dev.
- **AI assistance:** most harness, policy and report code was written with Claude. Disclose this in the final report.
- **Rollback limitation:** rollback goes back exactly one checkpoint (every 10 steps), so this is a coarse test of rollback. Report it that way.

## Open items

- Final framing of the contribution, given Srinivasan et al. (Nov 30: under discussion).
- Rewrite the final-report prose in our own words (course LLM policy); review the figures at print size.
- Peer review (Dec 11).

## Related work (Nov 2)

Abstract-level reads from Nov 2. Check the full papers before citing details.

- **AgentRewind** (Zhuang et al., 2026, [arXiv:2608.14380](https://arxiv.org/abs/2608.14380)): aligned context and file checkpoints, rewind with memory.
- **Rollback-Induced Reflection** (Yu et al., 2026, [arXiv:2609.18304](https://arxiv.org/abs/2609.18304)): rollback as when / where / what-to-keep control.
- **From Uncertainty to Action: Learning to Steer LLM Agents** (Li et al., 2026, [arXiv:2610.09115](https://arxiv.org/abs/2610.09115); its method is called VoS, Value of Steering): about 82,000 counterfactual continuations over 1,864 trajectories on non-coding benchmarks; learns where to steer.
- **Same Winners, Different Success Rates** (Xu et al., 2026, [arXiv:2609.34215](https://arxiv.org/abs/2609.34215)): when every action fails, rankings look stable while success is near zero. Report the all-fail fraction alongside rankings.
- **ARCHER** (He et al., 2026, [GitHub](https://github.com/Qijia-He/ARCHER)): reflect / replan / escalate routing with conformal budget calibration.
- **BAGEN** (Lin et al., 2026, [arXiv:2606.00198](https://arxiv.org/abs/2606.00198)): budget-aware continue / stop / alert.
- **Bayesian control for coding agents** (Papamarkou et al., 2026, [arXiv:2606.24453](https://arxiv.org/abs/2606.24453)): evidence / refine / verify / stop for a single candidate.
