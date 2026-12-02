"""Baseline recovery policies (issue #7). AI-assisted (Claude); see policies/README.md.

A policy maps the Observation at a decision point to one of the five actions. It sees
only what a deployed controller could see (visible tests, steps, spend, whether the
agent submitted, earlier checkpoints), never held-out results.
"""

from __future__ import annotations

from dataclasses import dataclass, field

ACTIONS = ("continue", "reset_context", "rollback", "restart", "stop")
# Optional arms (harness/actions.py EXTRA_ARMS): restart with the rest of the step cap.
# Offered only when every episode has data for them.
EXTRA_ACTIONS = ("restart_full",)


@dataclass(frozen=True)
class Observation:
    label: str                   # e.g. "cp10" or "early-submit@7"
    kind: str                    # "fixed", "early_submit" or "early_exit"
    step: int                    # steps used by the base trajectory so far
    steps_left: int              # step cap minus step
    is_last: bool                # no later decision point exists on the base path
    submitted: bool              # the agent submitted at (or just before) this point
    visible_pass: bool           # visible tests pass on the current files
    visible_failed: int          # failed + errored visible tests
    tokens_so_far: int           # raw tokens spent by the base trajectory so far
    history: tuple = field(default_factory=tuple)   # visible_pass at earlier checkpoints, oldest first
    visible_passed: int = -1     # passing visible tests (0 when they did not run; -1 unknown)
    visible_tests: bool = True   # the task has visible tests at all (6 of the 24 SWE-bench Pro dev tasks do not)
    branch_steps: int = 10       # steps each recovery branch gets ([schedule] branch_steps; 20 on DeepSWE)


class Policy:
    name = "policy"

    def act(self, obs: Observation) -> str:
        raise NotImplementedError

    def __repr__(self) -> str:
        return self.name


class AlwaysContinue(Policy):
    """Never intervene: follow the trajectory to the step cap."""
    name = "always-continue"

    def act(self, obs):
        return "continue"


class StopOnSubmitAndVisiblePass(Policy):
    """PRIMARY stop baseline (team decision, Nov 3): stop when the agent has submitted
    AND the visible tests pass; otherwise continue.

    The naive rule below is kept only as a labeled reference: on refactoring tasks the
    untouched repo already passes its own visible tests, so "visible pass" alone stops
    on unfinished work.
    """
    name = "stop-on-submit-and-visible-pass"

    def act(self, obs):
        return "stop" if obs.submitted and obs.visible_pass else "continue"


class StopOnVisiblePass(Policy):
    """REFERENCE ONLY (naive): stop as soon as visible tests pass; otherwise continue.

    Shown for comparison with the pilot's finding. On these tasks it can stop at the
    first checkpoint even when nothing was done, which the false-acceptance metric shows.
    """
    name = "reference:stop-on-visible-pass-naive"

    def act(self, obs):
        return "stop" if obs.visible_pass else "continue"


class RestartAfterKFailures(Policy):
    """Restart once the visible tests have failed at k consecutive checkpoints."""

    def __init__(self, k: int):
        self.k = k
        self.name = f"restart-after-{k}-failures"

    def act(self, obs):
        run = 0
        for passed in (*obs.history, obs.visible_pass):
            run = 0 if passed else run + 1
        return "restart" if run >= self.k else "continue"


class ResetOnSchedule(Policy):
    """Reset context at a fixed step (default: the last decision point); continue elsewhere."""

    def __init__(self, at_step: int | None = None):
        self.at_step = at_step
        self.name = f"reset-at-{at_step}" if at_step is not None else "reset-at-last"

    def act(self, obs):
        due = obs.is_last if self.at_step is None else obs.step >= self.at_step
        return "reset_context" if due else "continue"


class AcceptSubmit(Policy):
    """The plain agent, without the harness's "keep working" nudge (Nov 30).

    always-continue rejects the agent's own submission: at a submit decision point the
    harness sends a continue_after_submit message. The plain mini-SWE-agent stops there and
    its files are graded. So:
      - the agent submitted (early_submit, or a submit that lands on step 10/20): stop;
      - early_exit (the run ended on an error, e.g. RepeatedFormatError after 3 truncated
        replies): stop. The plain agent's run also ends there and its current files are
        what gets graded; "continue" at that point is a harness resume the agent never had;
      - fixed step-10/20 points without a submission: continue (to the 30-step cap).
    Differs from cost_frontier's "stop on agent submit" rule only at early_exit points.
    """
    name = "accept-submit"

    def act(self, obs):
        return "stop" if obs.submitted or obs.kind == "early_exit" else "continue"


class FixedAction(Policy):
    """Take one action at the first decision point it is offered (README: each single fixed action)."""

    def __init__(self, action: str):
        assert action in ACTIONS + EXTRA_ACTIONS
        self.action = action
        self.name = f"fixed-{action}" if action != "continue" else "always-continue"

    def act(self, obs):
        return self.action


def baselines(k_values=(1, 2), extra_actions=()) -> list[Policy]:
    """The README's baseline set: always continue, stop on submit + visible pass (the
    naive visible-pass-only rule is included as a labeled reference), restart after k
    failures, each single fixed action, scheduled reset, and accept-submit (the plain agent)."""
    out: list[Policy] = [AlwaysContinue(), StopOnSubmitAndVisiblePass(), StopOnVisiblePass()]
    out += [RestartAfterKFailures(k) for k in k_values]
    out += [FixedAction(a) for a in ACTIONS if a != "continue"]
    out += [FixedAction(a) for a in extra_actions]
    out += [ResetOnSchedule()]
    # Last, so that ties for the best baseline still go to the earlier baselines and the
    # existing reports change only by this row (Nov 30).
    out += [AcceptSubmit()]
    return out
