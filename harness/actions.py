"""Checkpoints and the five recovery actions (issue #6, README "Scope decisions").

A checkpoint is (files, message history) at a step of the base trajectory:
files are a commit in the CheckpointStore, history is the exact message list.
Checkpoint 0 is the start state: original files and the initial two messages.

Each action turns a decision point into a starting state for a 10-step branch:

| action        | files                         | history                                   |
|---------------|-------------------------------|-------------------------------------------|
| continue      | current                       | current                                   |
| reset_context | current                       | fresh: task + current diff + latest       |
|               |                               | visible test output (no summary)          |
| rollback      | previous checkpoint's         | previous checkpoint's                     |
| restart       | original                      | fresh: task only                          |
| stop          | current (graded, no rollout)  | -                                         |
| restart_full  | original                      | fresh: task only                          |

restart_full (extra arm, team, Nov 18) is restart with the rest of the step cap
(step_cap - decision step) instead of branch_steps. It is not one of the five actions:
the main comparison keeps the cost-matched 10-step restart, and this arm lets the
lambda sweep decide whether restart is worth its cost. It runs only when listed in
[schedule] extra_arms. When the rest of the cap equals branch_steps it is exactly
restart, so the runner reuses restart's samples.

Edge cases (decided by the team, Nov 2):
- Rollback at the first decision point goes back to checkpoint 0, which is exactly
  restart's starting state. `equivalent_to = "restart"` makes the runner reuse
  restart's samples instead of paying twice, so that decision point has three
  distinct rollout actions, not four.
- If the history ends in a submission, a branch that keeps it (continue, or rollback
  to a submitted checkpoint) drops the exit marker and adds the fixed, neutral
  `continue_after_submit` user message. It does not say whether the submission was right.
"""

from __future__ import annotations

import copy
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROLLOUT_ACTIONS = ("continue", "reset_context", "rollback", "restart")
ALL_ACTIONS = ROLLOUT_ACTIONS + ("stop",)
EXTRA_ARMS = ("restart_full",)   # optional arms, see the docstring


@dataclass
class Checkpoint:
    label: str                 # "start", "cp10", "cp20", or e.g. "early-submit@7"
    step: int                  # steps taken in the base trajectory so far
    commit: str
    messages: list[dict]
    submitted: bool = False
    visible: dict = field(default_factory=dict)   # visible test result at this point
    # "start" (step 0), "fixed" (a scheduled step), "early_submit" (the agent submitted
    # before the next scheduled step), or "early_exit" (it stopped for another reason,
    # e.g. repeated format errors). Analyze early decision points separately (team, Nov 2).
    kind: str = "fixed"
    base_exit_status: str = ""   # how the base segment ending here stopped (StepsExhausted, Submitted, ...)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=1))

    @classmethod
    def load(cls, path: Path) -> "Checkpoint":
        return cls(**json.loads(path.read_text()))


@dataclass
class BranchStart:
    action: str
    commit: str
    messages: list[dict]
    first_step: int            # step number the branch's first call counts as (+1)
    source: str                # label of the checkpoint the state comes from
    equivalent_to: str | None = None


def history_for_resume(messages: list[dict], continue_after_submit: str) -> list[dict]:
    """A history we can send again: drop a trailing exit marker, add the neutral nudge."""
    msgs = copy.deepcopy(messages)
    if msgs and msgs[-1].get("role") == "exit":
        msgs.pop()
        # With tool calling, the submission is a tool call whose result the exit marker
        # replaced. The API requires every tool call to be answered by a tool result, so
        # the nudge goes there (fixed, neutral text either way). Found in the first real
        # stage 2 branch, Nov 12. The scripted test model also uses tool calls.
        last = msgs[-1] if msgs else {}
        pending = [c["id"] for c in (last.get("tool_calls") or [])] if last.get("role") == "assistant" else []
        if pending:
            msgs += [{"role": "tool", "tool_call_id": i, "content": continue_after_submit} for i in pending]
        else:
            msgs.append({"role": "user", "content": continue_after_submit})
    return msgs


def build(action: str, checkpoints: list[Checkpoint], i: int, *, task_prompt: str,
          agent, templates, store, output_chars: int) -> BranchStart:
    """Starting state for `action` at decision point checkpoints[i] (i >= 1)."""
    if not 1 <= i < len(checkpoints):
        raise ValueError("decision points are checkpoints[1:]")
    cp, prev, start = checkpoints[i], checkpoints[i - 1], checkpoints[0]
    nudge = templates.continue_after_submit

    if action == "continue":
        return BranchStart(action, cp.commit, history_for_resume(cp.messages, nudge), cp.step, cp.label)

    if action == "reset_context":
        diff = store.diff(start.commit, cp.commit) or "(no changes yet)"
        test_output = (cp.visible.get("output_tail") or "(no test output recorded)")[-output_chars:]
        messages = agent.initial_messages(task_prompt, templates.reset_instance,
                                          diff=diff, test_output=test_output)
        return BranchStart(action, cp.commit, messages, cp.step, cp.label)

    if action == "rollback":
        return BranchStart(action, prev.commit, history_for_resume(prev.messages, nudge), prev.step,
                           prev.label, equivalent_to="restart" if i == 1 else None)

    if action in ("restart", "restart_full"):   # same start; restart_full only gets more steps
        return BranchStart(action, start.commit, agent.initial_messages(task_prompt), cp.step, start.label)

    raise ValueError(f"unknown rollout action {action!r} (stop has no rollout)")
