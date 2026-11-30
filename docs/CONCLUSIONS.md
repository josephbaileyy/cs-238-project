# Conclusions and what's left (Nov 30)

**Bottom line:** recovery actions (reset, rollback, restart) don't beat just letting the agent continue. The only real savings come from stopping once the task is solved. Data collection is done. What's left is the report.

## What we conclude

- Neither POMDP (the original one or Andres's progress-state one) beats always-continue, or the best simple stopping rule once cost counts.
- Even with perfect hindsight there is almost nothing to recover. The oracle's apparent gain was noise from choosing and scoring on the same repeats.
- So a better observation model can't help on this data. Andres's proposed model is already built (`policies/progress.py`) and ties always-continue.
- Applying one recovery action everywhere is worse than continuing on our dev sets. Cold restarts are worst.
- Continue is best or tied in almost every state. The exception is "no progress yet," where a full restart is slightly better (7 decision points, so treat it as a hint).
- The real waste is work after the task is solved. The plain agent, which accepts its own submissions, matches always-continue at lower cost (except on runs cut off by the 4k output limit).
- Fixing the environment (the 4k output cap) mattered more than any recovery action.

## Framing

A measurement study, not a new method. We run every recovery action from the same checkpoint, so we can bound what any recovery policy could gain. That bound is about zero; what's left is in stopping. This confirms Srinivasan et al. (2026) by a different method. We don't claim to improve on it.

## Don't claim

- That POMDP recovery doesn't work in general (one model, small samples).
- That the policies are equivalent (say "no detectable gain").
- That rollback is useless (we only tested a coarse one-checkpoint rollback).
- That full restart helps on hard tasks (2 of 9 tasks).

## What's left

- [ ] Everyone: agree on the framing above.
- [ ] Everyone: rewrite the report in your own words. Course policy allows AI-written code but not AI-written report text. `docs/final_report/final_report.pdf` is a complete AI draft to work from; it's watermarked so it can't be submitted by accident.
- [ ] Everyone: confirm the contributions section and update the AI disclosure to match how you wrote it.
- [ ] Run `python3 docs/final_report/check_facts.py`, then submit on Gradescope by Fri Dec 4.
- [ ] Peer review by Fri Dec 11.
