"""mini-SWE-agent's DefaultAgent, made resumable and step-capped by us (issue #6).

DefaultAgent.run() always starts from a fresh history. A recovery branch has to
start from a checkpoint's history instead, so `run_steps(messages, n)` continues an
existing message list for exactly n steps and then returns. The step and step
counting are ours (the probe found the CLI's --max-turns approximate); everything
else (step(), execute_actions(), message formats) is mini-SWE-agent's code.

One step = one model call plus executing its actions. A call that comes back
malformed (FormatError) still costs a step, because it was billed.
"""

from __future__ import annotations

import copy
import time

from minisweagent.agents.default import DefaultAgent
from minisweagent.exceptions import FormatError, InterruptAgentFlow

from .ledger import Ledger, usage_from_response


class BranchAgent(DefaultAgent):
    def __init__(self, model, env, ledger: Ledger, templates, *, run_id: str, task_id: str,
                 branch: str, max_consecutive_format_errors: int = 3):
        super().__init__(model, env, system_template=templates.system,
                         instance_template=templates.instance, step_limit=0, cost_limit=0,
                         max_consecutive_format_errors=max_consecutive_format_errors)
        self.ledger = ledger
        self.run_id, self.task_id, self.branch = run_id, task_id, branch
        self.step_index = 0  # global step number along this branch's lineage

    def initial_messages(self, task: str, instance_template: str | None = None, **template_vars) -> list[dict]:
        """System + first user message, rendered exactly as DefaultAgent.run() would."""
        self.extra_template_vars |= {"task": task, **template_vars}
        instance = instance_template or self.config.instance_template
        return [self.model.format_message(role="system", content=self._render_template(self.config.system_template)),
                self.model.format_message(role="user", content=self._render_template(instance))]

    def run_steps(self, messages: list[dict], n_steps: int, first_step: int) -> dict:
        """Continue `messages` for at most n_steps steps. Returns exit status and steps used."""
        self.messages = copy.deepcopy(messages)
        self.step_index = first_step
        # Each segment starts like a fresh branch, so a base-trajectory segment is an
        # exact continue sample (the runner reuses it as continue repeat 0).
        self.n_consecutive_format_errors = 0
        status, taken = "StepsExhausted", 0
        while taken < n_steps:
            taken += 1
            try:
                self.step()
                self.n_consecutive_format_errors = 0
            except FormatError as e:
                self.add_messages(*e.messages)
                self.n_consecutive_format_errors += 1
                if 0 < self.config.max_consecutive_format_errors <= self.n_consecutive_format_errors:
                    status = "RepeatedFormatError"
                    break
            except InterruptAgentFlow as e:  # Submitted (from the sandbox's submit check)
                self.add_messages(*e.messages)
            if self.messages[-1].get("role") == "exit":
                status = self.messages[-1].get("extra", {}).get("exit_status", "exit")
                break
        return {"exit_status": status, "steps_taken": taken}

    def query(self) -> dict:
        """Budget check, one model call, ledger entry. Replaces DefaultAgent.query()."""
        self.ledger.check(self.messages)   # raises BudgetExceeded before anything is spent
        self.step_index += 1
        t0 = time.monotonic()
        try:
            message = self.model.query(self.messages)
        except FormatError as e:           # billed even though unusable: log it, then re-raise
            self._log_call(e.messages[0].get("extra", {}), time.monotonic() - t0)
            raise
        self._log_call(message.get("extra", {}), time.monotonic() - t0)
        self.n_calls += 1
        self.add_messages(message)
        return message

    def _log_call(self, extra: dict, latency_s: float) -> None:
        self.ledger.record(usage=usage_from_response(extra.get("response") or {}),
                           run_id=self.run_id, task_id=self.task_id, branch=self.branch,
                           step=self.step_index, latency_s=latency_s)
