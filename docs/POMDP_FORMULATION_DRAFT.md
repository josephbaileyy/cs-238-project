# Recovery control for coding agents as a POMDP (draft)

*Drafted with Claude Code (AI-assisted, so disclose it in the report). It matches the harness on `difficulty-probe` @ 9e7b505.*

## Problem

A coding agent (mini-SWE-agent with Claude Haiku 5.5) works on a repository task in steps; one step is one model call. A **controller** sits above the agent. At certain moments it decides whether to let the agent keep going, to change what the agent keeps (its context, its code, both, or neither), or to stop and accept the current code. The controller cannot see whether the code is actually correct, because correctness is judged by held-out tests it never runs. It sees only weak signals: the visible test results, whether the agent claims to be done, and how much has been spent. The goal is to maximize the probability of a correct final solution minus a cost on tokens spent.

The problem is partially observable for two reasons:
- **The visible tests are a noisy, gameable proxy.** In probe B, all 3 click runs passed their visible tests by editing an existing test, yet failed held-out.
- **The agent's claim of being done is unreliable.** 11 of 18 early submissions were wrong.

## Decision epochs

The controller acts at decision times t₁ < t₂ < … in a step budget of N steps:

- **Scheduled points**: steps 10 and 20.
- **Submission points**: any step where the agent tries to submit, i.e. claims to be done (`early_submit`), or exits early (`early_exit`).

Submission points are where most failures happen. In probe B, most unsolved trajectories ended in a wrong early submission rather than by running out of steps, so a fixed schedule alone would miss them. At a submission point the actions have a natural reading:
- `stop` accepts the submission.
- `continue` rejects it: the agent gets a fixed, neutral "keep working" message that doesn't reveal whether the submission was correct.

After an early submission there are no later scheduled points in the current harness, so that decision is the last one for the trajectory.

**Episode structure (as the data supports it).** The controller follows the base trajectory and makes **at most one recovery choice**:
- `continue` at a non-final decision point follows the base trajectory to the next decision point. The harness records that segment as a continue sample.
- Any other action, or `continue` at the last point, runs one branch of up to 10 steps. That branch is graded and **ends the episode**. Branches have no later decision points of their own.

So a policy is a rule for *when* to leave the base trajectory, and *which* action to take when it does. This is an optimal-stopping problem with a choice of exit action. Allowing a sequence of recovery actions (e.g. reset, then later roll back) would need branches to get decision points of their own. That is possible future work, not part of the current design.

## State

s = (x, h), where x is fully observed and h is hidden.

**Observed part x**
- the current step t and the remaining budget N − t
- the decision kind κ ∈ {fixed, submit, exit}
- the tokens spent so far, C_t
- the checkpoint history: the code snapshot and message history at each earlier decision point (what rollback returns to)

**Hidden part h = (d, q)**
- **d ∈ {easy, hard}**: task difficulty for this agent. It's static. We include it because outcomes are strongly clustered by task: most tasks are 3/3 or 0/3 across repeats.
- **q ∈ {S, C, R, X}**: the status of the current attempt.
  - **S, solved**: the current code passes the held-out tests.
  - **C, on track**: not solved yet, but continuing with the current code and context is likely to solve it within budget.
  - **R, stuck in context**: the code is a usable base, but the conversation has gone wrong (a wrong hypothesis, a long failed debugging loop). A fresh context on the same code would help.
  - **X, bad code**: the current code is a poor base, e.g. the wrong fix or an edited test. Recovery needs an earlier checkpoint or a clean start.

Each value of q is meant to be the condition under which one action is the best choice: S → stop, C → continue, R → reset_context, X → rollback or restart. That is what makes this formulation different from a plain stop/continue problem.

The agent's self-reported confidence is **not** part of the state. At most it would be a noisy observation, and the current harness doesn't record it.

## Actions

A = {continue, reset_context, rollback, restart, stop}

| Action | Code kept | History kept |
|---|---|---|
| continue | current | current |
| reset_context | current | fresh: task + current diff + latest visible test output |
| rollback | previous checkpoint's | previous checkpoint's |
| restart | original repo | fresh: task only |
| stop | current (graded); episode ends | — |

Every action except stop runs a branch of up to 10 agent steps, which ends at the next decision point (a scheduled step, a submission, or the end of the budget). At the first decision point, rollback is the same as restart.

## Observations

At each decision point the controller observes o = (κ, v, f, C_t, v_hist):
- κ: the decision kind
- v ∈ {0,1}: whether all visible tests pass
- f: the number of failing visible tests
- C_t: tokens spent so far
- v_hist: the visible results at earlier checkpoints

The held-out results are never part of o; a test in `policies/` enforces this.

**Observation model P(o | h).** Visible tests provide evidence, not ground truth:
- **False acceptance.** P(v = 1 | q ≠ S) is non-trivial. The agent can make visible tests pass with a wrong fix, or by editing tests.
- **Uninformative passes.** An untouched repository often already passes its visible tests, so a pass early in the trajectory says little.
- **The submission signal.** κ = submit is itself evidence. It shifts belief toward S, but only weakly: in probe B, 7 of 18 early submissions were correct.

We estimate P(v, κ | q, d) empirically from the pilot runs, where held-out labels are available after the fact. The labels are used to fit the model and are never given to the controller.

## Transitions

T(s′ | s, a) is not known in closed form. The environment is a simulator: running the agent for a 10-step branch. We estimate it from rollouts. The pilot runs every rollout action from every checkpoint, with repeats (rollback at step 10 reuses restart's samples), and grades each branch's end state on the held-out tests.

The data do **not** label q directly; only the held-out result at the end of a branch is observed. Two ways to handle this:
- **(a) Define q by its outcomes.** At a checkpoint, q is the action whose branches succeed: S if stopping passes, C if continue's branches pass, and so on. This gives a direct estimate of P(success | a, checkpoint), which is all a one-recovery-choice policy needs.
- **(b) Treat q as truly latent**, and fit P(o | q) and P(success | q, a) by EM over the outcome tables.

(a) is simpler and fits the data's structure, so it's the starting point.

Observed variables follow deterministically: t′ = t + steps taken, C′ = C + tokens used.

## Reward

On `stop`, the reward is R = 1[held-out tests pass] − λ·C_total.

- Success means all held-out tests pass: FAIL_TO_PASS and PASS_TO_PASS for SWE-rebench tasks; the fixed checker plus behavioral tests for RefactorBench tasks.
- Cost is in **tokens**, counting uncached input, cache writes, cache reads and output. We also report a price-weighted version.
- λ is swept over a range to trace a success-vs-cost frontier, rather than fixed in advance.
- There's no discounting, since the horizon is finite and short.

## Solution approach

The belief is a distribution over 8 hidden values (2 difficulties × 4 statuses), and the base trajectory has at most 2–3 decision points (steps 10 and 20, and possibly a submission), so the problem is small:

1. **Belief update.** Along the base trajectory, apply Bayes' rule with the empirical observation model: b′(h′) ∝ P(o′ | h′) Σ_h T(h′ | h, continue) b(h). The prior on d can be uniform, or informed by repo or task features.
2. **Planning.** At each decision point, compare the expected reward of each exit action, Σ_h b(h)·[P(success | h, a) − λ·E[cost | a]], with the value of continuing to the next decision point. This is exact backward induction over at most 3 points, with QMDP as a cheaper comparison.
3. **Baselines.** These are the policies in `policies/`:
   - always continue;
   - **stop on submit + visible pass** (the primary stop baseline); plain "stop on visible pass" serves only as a naive reference, because the untouched repo often passes already;
   - restart after k failed checkpoints;
   - each fixed action at the first decision point;
   - reset at the last point;
   - an oracle that sees held-out results (an upper bound only).
4. **Evaluation.** Offline, with `policies/evaluate.py` on the outcome tables, so no new model calls are needed. Each action's outcome is the mean over its repeats. Leave-one-task-out: the models are fitted on all other tasks and the policy is evaluated on the held-out one, because repeats within a task aren't independent. Metrics are averaged per task first, then over tasks: success rate under the fixed and original checkers, false acceptance, tokens and price-weighted cost, and the success–cost frontier across λ.

## How this differs from prior work

Papamarkou et al. (2026) treat one candidate solution and choose among gathering evidence, refining, verifying, or stopping. Here the controller chooses **which parts of the agent's state to keep**: context only, code only, both, or neither. It uses checkpoints to undo bad trajectories, not just to refine the current one.

## Limitations

- **Few independent tasks.** Outcomes cluster by task, so the effective sample size is the number of tasks, not runs. After excluding the two tasks whose tests are stricter than their issues (pyjanitor, wtforms), only about 6 dev tasks remain, so we're adding tasks before stage 2.
- **One agent, one model.** Haiku 5.5 at temperature 1, on Feb–Mar 2026 issues. The learned policy may not carry over to other agents.
- **Hand-chosen hidden state.** q is a modelling choice, not something the harness measures directly. Its values are inferred after the fact from which branch actions succeed.
