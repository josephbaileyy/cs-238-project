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

Fill these in at kickoff (#2):

- Benchmark subset:
- Worker model and settings:
- Token budget per task:
- Action definitions and roll-back rule:
- Checkpoint schedule:
- Total compute budget and who pays:
- Owners (benchmark / harness / decision model):

## Re-checking the pilot without model calls

```sh
cd pilot
python3 analyze.py
python3 audit.py
```

`pilot/` is a frozen record of the exploratory run: don't edit its files, because its records fingerprint the original code. New collection code goes in a separate harness (#6). Note that the pilot's macOS sandbox profile hard-codes `/Users/josephbailey`; the new harness should generalize that.
