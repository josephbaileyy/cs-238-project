# Conclusions and what's left (Dec 2)

**Bottom line:** for a capable coding agent, knowing what state it's in is worth almost nothing for choosing a recovery action. It would be worth something for deciding when to stop, but the signals a controller can see can't tell when the agent is already done, so the agent's own submit is the best stop we can run. Recovery is limited by the actions; stopping is limited by what we can observe. All data collection is finished (Dec 2).

## What we conclude

- **No recovery policy can win here, not just ours.** Scored fairly, even perfect hindsight doesn't beat letting the agent continue. So no POMDP formulation can either: we tried 8 in total, and their few positive results are what chance would give. This holds on DeepSWE too (harder tasks, 60 steps): a fresh attempt sometimes solves tasks that continuing never does, but nothing tells you which tasks those are.
- **Throwing away work is what hurts.** At equal step budgets, continuing beats both resetting the context and restarting, and restarting is worst. Restarting from scratch fails even on tasks that were already solved. Continuing from a solved state never broke the solution.
- **Stopping is where the value is**, on the SWE-rebench and SWE-bench Pro sets. Knowing when the agent is already done would save real money at no loss in success. The plain agent (accept its own submit) gets part of that. On DeepSWE the agent is rarely done early and runs cost far more, so a fixed stop rule does as well as perfect information there.
- **But "done" is nearly invisible.** Before the agent submits, our signals detect "already solved" at about chance on two datasets and only moderately on the third (the 32k SWE-bench Pro set). The best runnable policies capture about a quarter to a half of the stopping value.
- **STOPGRID confirms it step by step (pre-registered, outcome B).** Grading after every step on the 24 SWE-bench Pro dev tasks: 17 tasks get solved, 38% of their spend comes after that point, and continuing never broke a solution (0 of 17). A perfect verifier would cut spend by 54% at no loss. But no stopping rule built from the agent's signals beats its own submit: the pre-registered rule saves almost nothing (8% of the possible saving) and risks success, and the stopping POMDP loses more.
- **Flagging for review has the same problem.** If a wrong fix is costly and the controller can hand the task to a human, hindsight shows real value. A pre-registered POMDP with a flag action didn't capture it, for the same reason: it can't tell a passing run from a failing one.
- **Fixing the environment beat any recovery policy.** Raising the output cap helped far more than the best possible recovery choice.

## Framing

A measurement study. Because we branch every action from the same checkpoint, we can bound what any policy could gain and split it into value for recovery vs value for stopping. The decision problem here is about observation, not action selection. Better detectors of "already done" or "this fix is wrong" are what would help.

## Don't claim

- That this holds for every agent or task set (one model, small samples).
- That the policies are equivalent (say "no detectable gain").
- That rollback is useless (we only tested a coarse one-checkpoint rollback).
- That the fair-scoring oracle is our invention (others already do it).
- That DeepSWE has room above always-continue (that's the in-sample oracle; it disappears when scored fairly).

## What's left

- [x] STOPGRID run (Andres, Dec 2; PR #50). No more runs: data collection is frozen.
- [ ] Everyone: agree on the framing above.
- [ ] Everyone: rewrite the report in your own words. Course policy allows AI-written code but not AI-written report text. `docs/final_report/final_report.pdf` is a complete AI draft to work from; it's watermarked so it can't be submitted by accident. Every number must be in `docs/final_report/FACTS.md` (`check_facts.py` enforces it).
- [ ] Everyone: confirm the contributions section, and update the AI disclosure to match how you wrote it.
- [ ] Run `python3 docs/final_report/presubmit.py` until it passes, then submit on Gradescope by Fri Dec 4.
- [ ] Peer review by Fri Dec 11.
