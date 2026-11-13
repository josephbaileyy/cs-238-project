# Status Update: Recovery Strategies for Coding Agents

**Team:** Andres Garcia, Joseph Bailey, Mohammed Uddin · AA228/CS238, Fall 2026 · Nov 13

## Problem (restated)

When an LLM coding agent goes wrong, it can keep going, clear its context, roll back to a checkpoint, start over, or stop and submit. Each option costs compute, and the agent can't see whether its current code is correct: correctness is judged by hidden tests. We model the choice as a POMDP for a controller that sits above the agent.

- **Decision points:** fixed steps 10 and 20, plus every time the agent tries to submit.
- **Actions:** continue, reset context, roll back, restart, stop.
- **Hidden state:** the task's difficulty and the status of the current attempt: solved, on track, stuck in its context, or built on bad code. Each status matches the action that would fix it.
- **Observations:** visible test results, whether the agent submitted, and tokens spent. Visible tests are treated as noisy evidence, not truth.
- **Reward:** held-out success minus λ × tokens. Sweeping λ traces a success–cost frontier.

Transitions and observation probabilities are estimated from rollouts. Because the belief space is small (8 hidden states, at most 3 decisions), we can plan exactly, and we compare against fixed-action baselines.

**Change from the proposal:** we now treat submission attempts as decision points. In our probes, most failures came from the agent submitting a wrong fix early, not from running out of steps.

## What we've done

- **Harness.** Built on mini-SWE-agent (Claude Haiku 5.5). It has:
  - a sandbox for running agent code;
  - checkpoints that save both the code and the message history;
  - all five recovery actions, branched from the same checkpoints;
  - a per-call token ledger and a spend cap;
  - grading on held-out tests the agent never sees.
- **Benchmark audit.** We audited every RefactorBench checker against its task text. Some rejected correct solutions, so we added minimal fixed checkers plus our own behavioral tests. Validation results:
  - all 16 reference solutions pass;
  - all 33 deliberately broken solutions are rejected by the behavioral tests (9 of them pass the original checker alone);
  - 3 alternative correct solutions are accepted by the fixed checkers.
- **Pilot results.** Total spend so far is $0.52 of a $15 cap.

| Stage | Runs | Unsolved | Takeaway |
|---|---|---|---|
| Stage 1: single RefactorBench tasks | 60 | Only 1 task ever failed | 55 of 60 runs submitted before step 10, so it's too easy |
| Probe A: combined RefactorBench tasks (2–3 per run) | 9 | 2 | Still too easy |
| Probe B: GitHub issues from SWE-rebench, Feb–Mar 2026 | 24 | 13 (54%) | In our 30–70% target range; 11 of 18 early submissions were wrong |

- **Hand-check of the failures.** We read every failing run and compared it with the upstream fix:
  - **click:** a genuine wrong fix. The agent also edited an existing test so that its visible tests passed. This is exactly the false acceptance our observation model has to handle.
  - **pyjanitor and wtforms:** the hidden tests require behaviour the issue never asks for. We excluded both from the benchmark because their tests are too strict, which leaves 7 of 18 runs unsolved (39%).

**Decisions (Nov 12):**
- We're switching the benchmark from RefactorBench, which is saturated for Haiku, to recent GitHub issues from SWE-rebench.
- We drop tasks whose hidden tests are buggy or stricter than the issue.
- We're growing the task set to tens of tasks. Applying our fixed selection rule to all 167 Feb–Mar 2026 tasks adds 44 candidates (33 dev, 11 held-out), with splits fixed before any model run. Tasks that fail validation are dropped.

**What the pilot has and hasn't shown.** Every run so far was a base trajectory, used to calibrate difficulty. We haven't run any recovery action yet. Stage 2 is the first head-to-head comparison of the actions.

## Next steps and revised timeline

| By | What |
|---|---|
| Nov 16 | Build and validate the 44 new tasks; expect about 30 usable dev tasks |
| Nov 20 | Stage 2: every recovery action from every decision point, 3 repeats each. Up to about 7,000 calls and about $7, within our $15 cap |
| Nov 25 | Fit the observation and transition models; evaluate the POMDP policy and baselines with leave-one-task-out |
| Dec 4 | Final report |
| Dec 11 | Peer review |

**Risks:**
- Outcomes cluster by task, so the effective sample size is the number of tasks.
- We use one model at temperature 1, because Haiku 5.5 accepts only that.
- The Feb–Mar 2026 issues come before Haiku's training cutoff, so they may be partly seen.

If the adaptive policy doesn't beat the best fixed action, we will report that result.

## AI-assistance disclosure

We used Claude Code to write the pilot harness, benchmark tooling, grading fixtures and analysis scripts, and to draft parts of this update and the POMDP formulation. The team reviewed and edited everything.
