# Pre-registration: penalizing false acceptance, with a "flag" action (Nov 30)

AI-generated (Claude), offline, no model calls. Written and committed **before** any of
the numbers below were computed by `policies/false_acceptance.py`. Every comparison in
`results/false_acceptance/REPORT.md` is either listed here or labelled "exploratory".

## Where the hypothesis came from (disclosure)

An exploratory, post-hoc analysis on Nov 30 (scratch scripts, not in the repo) changed the
reward so that an accepted wrong fix costs c and added an "abstain" action. It reported, at
λ = 0, c = 1: cross-fit oracle room over the best of a few rules of +0.17 [+0.01, +0.36]
on SWE-rebench dev, +0.21 [−0.03, +0.44] on SWE-bench Pro 4k, +0.03 on Pro 32k;
leave-one-task-out learned maps lost (−0.08 to −0.21); and the rule "flag at the last
decision point unless the agent's own last test command passed" beat always-continue on
Pro 4k (0.264 vs 0.194). **That rule and the Pro 4k effect were found by looking at the
data.** The dev-set results below therefore re-derive, but cannot independently confirm,
the hypothesis. Only the held-out sets (never used in that exploration's rule choice) can.

## Data (unchanged, committed runs; loaded by `policies.headroom.dataset`)

| Role | Name | Tasks | Runs |
|---|---|---:|---|
| dev | `nov25-dev` (SWE-rebench) | 24 | `runs/stage2-issues/*` + `runs/stage2-restart-full` |
| dev | `swepro-hard` (SWE-bench Pro, 4k output) | 24 | `runs/swepro-hard/*` |
| dev | `swepro-hard2` (SWE-bench Pro, 32k output) | 24 | `runs/swepro-hard2/*` |
| held-out | `nov25-heldout` (SWE-rebench) | 9 | `runs/heldout-issues/*` |
| held-out | `swepro-heldout` (SWE-bench Pro) | 5 | `runs/swepro-heldout/*` |

`swepro-hard` and `swepro-hard2` are the same 24 tasks at two output caps, so they are not
independent samples (handled in the bootstrap below).

## Reward

Each policy ends an episode either by **accepting** a final state (any existing terminal
action: continue at the last point, stop, reset_context, rollback, restart, restart_full) or
by **flag** (abstain: hand the task to a human). Per episode:

- accept: R = S − c·FA − λ·cost, with S = held-out success of the final state (mean over the
  action's repeats, exactly as `policies.evaluate.rollout`), FA = 1 − S (the accepted state
  fails held-out: a **false acceptance**), cost = base prefix + mean branch cost (USD).
- flag: R = 0 − λ·(cost so far). No rollout, S = 0, FA = 0.

So R = S − c·FA − λ·cost in both cases, with S + FA + flag rate = 1. Averaged per task, then
over tasks (the evaluator's convention). At c = 0 this is the existing reward exactly.

**Definition note.** FA here is *any* accepted state that fails held-out (from the merge
decision's point of view every accepted wrong fix gets merged). `policies/evaluate.py`'s
`false_acceptance` column is narrower (visible tests pass and held-out fails); it is shown as
a descriptive column only.

**Grid:** c ∈ {0, 0.5, 1, 2, 4}; λ ∈ {0, 10}.

## Policies (all defined now)

1. **Baselines (non-flag):** every policy in `policies.baselines.baselines(extra_actions)`,
   incl. always-continue, stop-on-submit-and-visible-pass, accept-submit. "Best baseline" at
   each (dataset, c, λ) = the highest-reward baseline chosen **in-sample** (repo convention;
   favours the baseline). Ties go to the earlier baseline in list order.
2. **always-flag:** flag at the first decision point.
3. **Flag rules, decision-point family (R1–R5).** Play always-continue; at the last decision
   point (detected at decision time by `policies.pomdp.is_last`) flag if the condition holds,
   else continue. Signals are those of `policies.progress.signals` at that point.
   - R1 `flag-unless-check-passed`: the agent's last test/build command in the window did not pass.
   - R2 `flag-unless-visible-ok`: visible tests fail (a task with no visible tests counts as ok).
   - R3 `flag-unless-check-or-visible`: neither R1's nor R2's "ok" holds (lenient).
   - R4 `flag-unless-check-and-visible`: not both hold (strict).
   - R5 `flag-unless-submitted`: the agent did not submit at this point.
4. **Flag rules, end-of-run gate family (G1–G3).** Play always-continue to its final state,
   then flag that state (after paying for it: R = −λ·full cost) if the condition holds,
   read per repeat from the final branch itself:
   - G1 `gate-check`: the last test/build command in the final 10 agent turns of the final
     trajectory did not pass (same regexes as `policies.progress`).
   - G2 `gate-visible`: visible tests fail on the final state (no visible tests → ok).
   - G3 `gate-submitted`: the run did not end with the agent's own submit.
5. **Progress POMDP + flag** (`policies/progress.py` model, MAIN observations
   momentum/check/submitted, fitted unchanged; flag added as an exit action worth 0 at every
   decision point including the last, and inside the continuation value). Accept values become
   (1 + c)·P̂(pass | b, a) − c − λ·cost(a). Solved **exactly** (two-level backward induction)
   and by **QMDP**. Dev: leave-one-task-out. Ties: the existing PREFERENCE order, flag last.
6. **Oracles:** in-sample (best plan per episode, chosen and scored on the same repeats) and
   cross-fit (choose on 2 repeats, score on the 3rd, mean of 3 folds; stop and flag have no
   sampling noise), over every (decision point, action) plan plus flag at every point.
   Upper bounds for the decision-point policies (1, 2, 3, 5), not policies themselves. They
   do **not** bound the G gates, which decide per repeat after seeing the final branch.

## Primary comparison (exactly one)

**Progress-POMDP+flag (exact, leave-one-task-out) minus the best baseline, reward at c = 1,
λ = 0, pooled over the three dev sets** (equal weight per dataset). 95% interval from a
paired, stratified task bootstrap (2,000 draws, seed 238): SWE-rebench tasks resampled as
one stratum; the 24 SWE-bench Pro tasks resampled as a second stratum, each draw taking a
task's 4k and 32k values together. **Positive on dev** iff the interval's lower end > 0.

## Confirmation test (held-out, run once)

Policies are frozen on dev, then played **once** on the held-out sets at c = 1, λ = 0:

- **C1 (confirmatory):** progress-POMDP+flag exact, fitted on `nov25-dev` → played on
  `nov25-heldout`; fitted on `swepro-hard2` → played on `swepro-heldout` (as
  `policies.progress --test`). Minus the best baseline (in-sample on the held-out set),
  pooled with equal weight per set, stratified bootstrap.
- **C2:** the single flag rule (among R1–R5, G1–G3) with the highest pooled dev reward at
  c = 1, λ = 0 (ties: list order), same comparison.

**Verdict wording, fixed now:** "confirmed" iff the pooled held-out interval's lower end > 0;
"directionally consistent, not confirmed" iff the point estimate > 0 but the interval
includes 0; "not confirmed" otherwise. With 14 held-out tasks the power is low; that is known
in advance.

## Secondary comparisons (pre-registered, all reported, all counted in the tally)

- S1: POMDP+flag exact and QMDP vs best baseline, each dev set and pooled, every (c, λ).
- S2: each rule R1–R5, G1–G3 and always-flag vs best baseline, each dev set and pooled, every (c, λ).
- S3: the same rules vs always-continue at c = 1, λ = 0 (the exploration's reference).
- S4: oracle rooms (in-sample, cross-fit) vs best baseline, every (dataset, c, λ). Reported
  as bounds; counted separately from policy comparisons.
- S5: C1 and C2 at every other (c, λ) on held-out.

**Tally:** for each family, the number of 95% intervals entirely above 0 and entirely below 0,
against the ≈2.5% per side expected by chance if there were no effect (intervals are
correlated across the grid, so this is a rough guide, not a correction).

## Mechanism (descriptive, no tests)

- **Threshold.** At a terminal choice with P = P(held-out pass | observations), accepting via
  an action of extra expected cost κ beats flag iff (1 + c)·P − c − λκ > 0, i.e. flag is optimal
  iff **P < τ = (c + λκ)/(1 + c)** (κ = 0 for stop: τ = c/(1 + c) = 0, 1/3, 1/2, 2/3, 4/5).
- **Can run-time signals estimate P?** At the last decision point, target = held-out success of
  continue@last (3 repeats, scored per repeat). Estimators, leave-one-task-out: (a) the progress
  POMDP's P̂ = Σ_s b(s)·P̂(pass | s, continue, last); (b) smoothed empirical pass rates per value
  of check, visible, submitted, and of all three jointly. Report AUC, Brier score vs the
  base-rate Brier, a reliability table (P̂ bins), and the share of last points with P̂ < τ(c).
  For G1–G3, the AUC of each end-of-run signal against the same repeat outcomes.

## Fixed implementation choices

Bootstrap: 2,000 draws, seed 238, percentile 95% intervals. Oracle ties: cheaper plan, then
non-flag. Code: `policies/false_acceptance.py`; output `results/false_acceptance/`; tests
`policies/tests/test_false_acceptance.py` (c = 0 reproduces `results/progress/*/results.json`
always-continue and oracle; flag never rolls out; in-sample oracle ≥ every decision-point policy).
Anything else in the report is labelled **exploratory**.
