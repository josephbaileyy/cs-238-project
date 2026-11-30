# Results draft for the Dec 4 report (Nov 29)

AI-assisted draft (Claude) for the team to edit. Every number comes from a file named next to it. Open items are at the end.

## 1. Setup in one paragraph

A Haiku 5.5 agent (mini-swe-agent) works on a task for up to 30 steps. At steps 10 and 20, or when it submits or exits early, a controller picks one action: continue, reset the context, roll back one checkpoint, restart (10 steps), restart with the remaining budget (restart_full), or stop. For each decision point we ran every action 3 times and graded the result with held-out tests. Policies are then compared offline on these outcomes: reward = held-out success − λ × cost.

## 2. Data

| Dataset | Tasks | Agent setup | Calls | Cost | Files |
|---|---:|---|---:|---:|---|
| SWE-rebench dev (Nov 25) | 24 | 4k output | | | `runs/stage2-issues/`, `results/nov25/` |
| SWE-rebench held-out (Nov 25) | 9 | 4k output | 2,141 | $1.57 | `runs/heldout-issues/`, `results/heldout/` |
| SWE-bench Pro Hard, first batch | 24 | 4k output, 2 CPUs | 5,180 | $4.48 | `runs/swepro-hard/`, `results/swepro/` |
| SWE-bench Pro Hard, recollected | 24 | 32k output, 6 CPUs | 5,590 | $6.30 | `runs/swepro-hard2/`, `results/swepro2/` |
| SWE-bench Pro Hard, held-out | 5 | 32k output, 6 CPUs | 1,003 | $0.83 | `runs/swepro-heldout/`, `results/swepro2/heldout/` |

The SWE-bench Pro tasks are 29 of the 51 tasks in Scale's official Hard split of SWE-bench Pro V2 (`v2/hard51_ids.txt` in scaleapi/SWE-bench_Pro-os), rebuilt as native arm64 images. On all 29, the reference fix passes our grading and the untouched repo fails it (`results/swepro/gold_check.json`, `results/swepro2/gold_check_heldout.json`).

## 3. Main result: no policy beats always-continue

Held-out success at λ = 0. POMDP rows are leave-one-task-out on dev sets, and fitted on dev for held-out sets.

| Dataset | Always-continue | POMDP (status states) | POMDP (progress states) | Oracle |
|---|---:|---:|---:|---:|
| SWE-rebench dev | 0.792 | 0.778 | 0.778 | 0.819 |
| SWE-rebench held-out | 0.111 | 0.111 | 0.111 | 0.259 |
| SWE-bench Pro, first batch | 0.597 | 0.597 | 0.597 | 0.681 |
| SWE-bench Pro, recollected | 0.917 | 0.917 | 0.917 | 0.931 |
| SWE-bench Pro held-out | 0.800 | 0.800 | 0.800 | 0.800 |

Sources: `results/progress/*/REPORT.md`, `results/swepro*/REPORT.md`, `results/heldout/REPORT.md`.

- The oracle picks the best action per episode in hindsight, among 6 actions with 3 repeats each. Part of its edge is selection on noise, so the real headroom is smaller than the gap shown.
- On SWE-rebench held-out, the only policy that reaches the oracle is always restarting with the full remaining budget (0.259, interval [0.04, 0.56]). That gain comes from 2 tasks.
- With cost weighted (λ = 10), the progress-state POMDP stops or resets early in some episodes but does not beat the best baseline anywhere. Reward against the best baseline: 0.403 vs 0.411 (Pro, first batch), 0.650 vs 0.647 (Pro, recollected), 0.661 vs 0.710 (Pro held-out), 0.645 vs 0.683 (SWE-rebench dev), −0.025 vs 0.097 (SWE-rebench held-out).

## 4. Why: two formulations, same answer

**Status-state POMDP** (`policies/pomdp.py`). Hidden state: which action would work (already solved, continue solves it, needs a reset, stuck), split into easy and hard tasks. Observation: (submitted, visible tests pass).

- The visible tests mislead on SWE-bench Pro. On 11 of the 18 tasks that have them, the correct fix makes some fail; 6 tasks have none (`results/swepro/NOTES.md`, finding 4).
- Treating "no visible tests" as its own observation value did not change any result.

**Progress-state POMDP** (`policies/progress.py`). Hidden state: measured held-out progress at the decision point (done, partial, none, broken). Observation, read from the trajectory: whether the agent edited files since the last checkpoint, the result of its last test or build command, and whether it submitted.

Held-out success by true state and action (`results/progress/*/REPORT.md`):

| True state | Dataset | continue | reset | restart | restart_full |
|---|---|---:|---:|---:|---:|
| partial | Pro, first batch | 0.27 | 0.13 | 0.10 | 0.20 |
| partial | Pro, recollected | 0.62 | 0.38 | 0.04 | 0.25 |
| none | Pro, first batch | 0.20 | 0.18 | 0.11 | 0.24 |
| none | Pro, recollected | 0.52 | 0.29 | 0.10 | 0.57 |
| none | SWE-rebench held-out | 0.03 | 0.03 | 0.00 | 0.14 |

- Even with the true state known, continuing is the best or near-best action in every state. So no observation model could have made the POMDP win: the limit is the actions, not the observations.
- The one consistent lead: when no new test passes yet, a long restart is a little better than continuing, on three datasets. The margins are 4 to 11 points on few decision points.
- The trajectory signals do track the state (for example, in the first Pro batch the agent had made no edits at 8 of 15 "none" points and at 2 of 19 "done" points). They just don't change the best action.
- No command or error output repeated even twice within a 10-step window at any of 150 decision points, so "looping" never occurs in these 30-step runs.

**Rollback** (`results/swepro2/rollback_check.json`). Over 48 decision points where rollback differs from restart, it never beats the best other action: 43 ties, 5 losses. Rollback here goes back exactly one 10-step checkpoint (limitation in `docs/HANDOFF_NOV25.md`).

## 5. Environment settings created fake "stuck" runs

The first SWE-bench Pro batch used a 4,096-token output limit and 2 CPUs per container, both inherited defaults.

- 18 of 24 tasks had replies cut off at the output limit; 61 of 614 rollout rows ended after three cut-off replies in a row.
- Cold builds took longer than the 120 s command limit (vuls: 202 s at 2 CPUs, 68 s at 6), so the agent often could not run its tests.
- Recollected with 32k output and 6 CPUs: no command timeouts, no cut-off exits, and the pass rate of one continued run rose from 0.50 to 0.82.

So most of the first batch's 8-point oracle gap came from the environment, not from states where recovery helps. We report the first batch as a misconfiguration we found and fixed, not as a separate setting.

## 6. Limitations

- **Small samples.** 24 + 5 and 24 + 9 tasks; intervals are wide (always-continue on the recollected batch: [0.79, 1.00]).
- **Task quality on SWE-rebench.** A fairness audit (Nov 25, 4 AI reviewers, not yet in the repo) judged at least 5 of the 9 held-out tasks too strict or likely broken, so their failures say little about recovery.
- **Easy for this agent.** Scale reports Haiku 5.5 at 52.9% on the Hard split and 87.2% on all 642 V2 tasks. Our 0.82 on 24 Hard tasks is higher than their Hard number; our setup allows 120 s per command against their 30 s, and we do not know how our 29 were chosen from the 51.
- **Possible contamination.** SWE-bench Pro's tasks were public before Haiku 5.5's training cutoff. Scale's own numbers share this, so it does not explain our gap to theirs.
- **Coarse actions.** One recovery choice per episode; rollback only to 10-step checkpoints; 30-step cap.

## 7. Open items

- DeepSWE (113 original tasks released after the cutoff, no visible tests). Trial on the 3 smallest tasks: Sonnet 5.5 and Haiku 5.5 each solve the same 2 of 3 (`results/deepswe/`).
- DeepSWE base-only screen, Haiku 5.5, 20 median-sized tasks (`results/deepswe/screen-haiku/`, task list in `benchmark/deepswe/screen_tasks.txt`): **9 of 20 solved**. 712 calls, $2.58, 190 agent minutes (median 6 per task), amd64 under emulation. One run per task, no step cap that binds (18 to 64 calls), $0.50 cost stop hit once.
  - By language: Go 3 of 6, Python 2 of 6, TypeScript 3 of 6, JavaScript 0 of 1, Rust 1 of 1.
  - 19 of 20 runs ended with the agent submitting. So the agent believes it is done when it is not: of the 11 failures, 5 miss exactly one hidden test and 9 miss five or fewer; only 2 miss most of them (goreleaser 7 of 29, kea 2 of 12).
  - This is the mix the project needs for success rate (about half solved). Whether recovery helps here is untested: the failures are near-misses the agent cannot see, which favours a review-style action over restart or rollback.
- Commit the Nov 25 fairness audit.
- `results/heldout/REPORT.md` (Nov 25) no longer reproduces byte for byte after the observation fix; check how much the numbers moved.
- Fill in calls and cost for the SWE-rebench dev row.
