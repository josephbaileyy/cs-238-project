# CS 238 Project: Recovery Strategies for Coding Agents

AA228/CS238 (Decision Making under Uncertainty), Fall 2026. Team: Andres Garcia, Joseph Bailey, Mohammed Uddin.

**Question:** when a coding agent stalls, should it continue, reset its context, roll back to a checkpoint, restart from scratch, or stop? And how should it decide under a compute budget? We model the choice as a POMDP.

## Repo layout

| Path | What it is |
|---|---|
| `proposal/proposal.pdf` | Submitted project proposal (Oct 23) |
| `docs/PROJECT_PACKET.md`, `docs/CS238_Teammate_Brief.pdf` | Team brief: question, formulation, pilot summary, proposed split |
| `docs/DECISION_MEMO.md` | Why this project was chosen and the planned recovery experiment |
| `pilot/` | Exploratory pilot: harness, six synthetic fixtures, recorded runs and results |
| `benchmark/` | Pinned RefactorBench subset, dev/held-out split, venvs and baseline test results (#4, #5) |
| `harness/` | Recovery-branch harness on mini-SWE-agent: sandbox, checkpoints, actions, token ledger, grading (#6) |
| `runs/`, `spend/` | #8 pilot run data and the cumulative spend ledger (committed after every run) |
| `policies/` | Baseline recovery policies and the offline evaluator over outcome tables (#7) |
| `research/` | Literature follow-up and research checks |

## Status

The pilot (`pilot/REPORT.md`) shows that the collection setup works, but its six synthetic tasks were too easy: all were solved before any recovery action, so it gives no evidence yet about recovery. The next step is a small real-task pilot. A RefactorBench subset is the candidate, with notes in `pilot/NEXT_DATASET.md`.

The pilot harness and fixtures were written with AI assistance. Disclose this in the status update and the final report.

## Plan

Work is tracked in [issues](../../issues) grouped by [milestone](../../milestones). Deadlines are 5 p.m. Pacific; confirm them on Gradescope.

| Milestone | Target |
|---|---|
| 1. Kickoff & setup | Nov 4 |
| 2. Real-task pilot (go/no-go) | Nov 11 |
| 3. Status update (1 page) | **Nov 13** |
| 4. Data collection & policy evaluation | Nov 25 |
| 5. Final report (4–6 pages) | **Dec 4** |
| 6. Peer review | **Dec 11** |

Labels mark the three work tracks (`benchmark`, `harness`, `decision-model`) plus `analysis`, `writing` and `setup`.

## Scope decisions

Decided Nov 2 (Jo and Mohammed). Items marked **OPEN** are still to be decided; don't settle them without the team.

**Contribution.** A head-to-head, cost-matched comparison of recovery actions (continue, reset context, roll back, restart, stop) from the same checkpoints on multi-file refactoring tasks. We then test whether a POMDP/belief-based controller beats the *best single fixed action* at equal cost. "Adaptive selection does not beat the best fixed action" is a valid, reportable outcome. Where possible, actions follow published definitions, so we compare published mechanisms rather than our own inventions (see [Related work](#related-work)).

| Decision | Choice |
|---|---|
| Benchmark | RefactorBench `requests_refactor` (10 tasks) + `flask_refactor` (6 tasks), pinned in `benchmark/tasks.toml`. Use the **base** problem variant (changed from lazy on Nov 2: 7 of the 16 lazy prompts omit identifiers that the checkers require, e.g. `complex_len`). If #8 hits a ceiling, the first difficulty knob is lazy prompts plus the required names. Dev/held-out split mixed across both repos (`benchmark/split.json`). |
| Worker | **Provisional:** Claude Haiku (`claude-haiku-5-5`) via the Anthropic API. It's the only provider reachable from the cloud workspace, it's cheap (the Nov 2 probe cost ~$0.13 for 5 tasks), and it caches prompts. Temperature 1: the plan was ~0.5–0.7 so repeats differ, but Haiku 5.5 accepts only temperature 1 (found at stage 0, Nov 9; the team chose to keep Haiku 5.5 rather than switch models). The pilot checks that the base failure rate at checkpoints is roughly 30–70%. **OPEN:** final confirmation with Andres. The API key comes from Andres: a dedicated key with a Console spend limit, passed as an environment variable and never committed. |
| Harness | mini-SWE-agent. A checkpoint is a git commit of the files plus the message-history prefix. |
| Horizon and checkpoints | 30-step cap per task. Fixed decision points at steps 10 and 20, scheduled in advance, never selected using hidden test results. Each recovery action gets 10 steps. Event-triggered checkpoints are an optional later comparison. |
| Continue | Same files, same history. |
| Reset context | Keep the files; fresh history with the task, current diff, and latest visible test output. No text summary of the prior attempt by default. |
| Roll back | Restore files and history at the previous checkpoint. No added memory by default. |
| Restart | Original files, fresh history (cold restart). |
| Stop | Submit the current state; grade it with the held-out tests. No rollout cost. |
| Carry-over ablation (optional, if budget allows) | Reset/rollback with vs. without a text summary of the failed attempt. Fail-Fast reports summary anchoring; AgentRewind and RIR carry memory. |
| Cost | Log input, cached-input, and output tokens separately per call. Report both **raw tokens** and **price-weighted cost**. Sweep the success-vs-cost trade-off weight to trace a frontier instead of fixing one value. |
| Metrics | Held-out success rate vs. cost per policy, plus **false acceptance** (visible tests pass, held-out fail) reported separately. |
| Baselines | Always continue; stop on visible-test pass; restart after k failures; each single fixed action. |
| Compute | ≈16 tasks × 2 checkpoints × 4 rollout actions × 3 repeats ≈ 384 branches, plus base trajectories. Tokens per branch are measured in the pilot first. The Nov 2 probe suggests tens of dollars on Haiku. The dry run (#6) prices it before any spend. Hard cap: **OPEN** (set with Andres alongside the key's Console spend limit; the harness ledger cap stays below it). Fallback order if over budget: repeats 3→2, then one checkpoint, then fewer tasks. |
| Where it runs | The cloud workspace, if the worker is Claude: only Anthropic's API is reachable from there. Any other provider means running on a laptop. Isolation: a git worktree per branch, with an optional Docker container (#6). |
| Owners | Benchmark (#4, #5) / harness (#6) / decision model (#3, #7): **OPEN** (leave one track for Andres) |
| Go/no-go fallback (Nov 11) | If there are no natural failures or the actions don't differ: lazier prompts or a weaker worker, changing one at a time. If still flat, narrow to continue-vs-stop (when to stop), which needs far less compute. |
| Comparability | We stay on RefactorBench rather than SWE-bench Verified or MettleBench. Note the limited direct comparability with prior numbers as a limitation. |

## Related work

Closest prior work, found Nov 2, 2026. These are abstract-level reads; check the full papers before citing details.

- **Fail-Fast, Restart-Smart** (Wang et al., 2026, [arXiv:2608.03222](https://arxiv.org/abs/2608.03222)): predicts failure from a run's prefix, then restarts with the old diff offered as an optional overlay. SWE-bench Verified; beats cold restart; reports that verbose summaries anchor the agent.
- **AgentRewind** (Zhuang et al., 2026, [arXiv:2608.14380](https://arxiv.org/abs/2608.14380)): aligned context and file checkpoints, rewind with memory. Compares continue, restart-with-experience, and rewind; uses mini-SWE-agent.
- **Rollback-Induced Reflection** (Yu et al., 2026, [arXiv:2609.18304](https://arxiv.org/abs/2609.18304)): rollback as when / where / what-to-keep control.
- **Value of Steering** (Li et al., 2026, [arXiv:2610.09115](https://arxiv.org/abs/2610.09115)): branches interventions at every step into an outcome table and learns when to intervene. A secondary summary says routing among mechanisms did not beat the best fixed one; verify this in the full paper.
- **ARCHER** (He et al., 2026, [GitHub](https://github.com/Qijia-He/ARCHER)): reflect / replan / escalate routing with conformal budget calibration, on single-function problems.
- **BAGEN** (Lin et al., 2026, [arXiv:2606.00198](https://arxiv.org/abs/2606.00198)): budget-aware continue / stop / alert; models are over-optimistic.
- **Bayesian control for coding agents** (Papamarkou et al., 2026, [arXiv:2606.24453](https://arxiv.org/abs/2606.24453)): evidence / refine / verify / stop for a single candidate.

**Gap we target:** each paper evaluates one mechanism against its own baselines. None compares the full action menu from the same checkpoints at matched cost on multi-file refactors, or uses a belief-based model to choose among them.

## Re-checking the pilot without model calls

```sh
cd pilot
python3 analyze.py
python3 audit.py
```

`pilot/` is a frozen record of the exploratory run: don't edit its files, because its records fingerprint the original code. New collection code goes in a separate harness (#6). Note that the pilot's macOS sandbox profile hard-codes `/Users/josephbailey`; the new harness should generalize that.
