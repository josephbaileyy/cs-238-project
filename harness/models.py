"""The worker model (real, via litellm) and a scripted fake for tests (issue #6).

Both return messages in the same shape mini-SWE-agent's LitellmModel produces
(OpenAI-style tool calls; `extra.actions`; `extra.response.usage`), and both format
observations with the same mini-SWE-agent helpers, so the agent, ledger and
checkpoints can't tell them apart. That is what lets the harness be tested end to
end without spending anything.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from typing import Any

from minisweagent.models.litellm_model import LitellmModel
from minisweagent.models.utils.actions_toolcall import format_toolcall_observation_messages

from . import config as hconfig

FAKE_MODEL = "fake/scripted"


class WorkerModel(LitellmModel):
    """mini-SWE-agent's LitellmModel; the key comes only from the environment."""

    def __init__(self, cfg: dict, templates: hconfig.Templates):
        w = cfg["worker"]
        if not os.environ.get(w["api_key_env"]):
            raise RuntimeError(f"{w['api_key_env']} is not set; real model calls need the provided key")
        # The key is NOT passed here: LitellmModel.serialize() writes this config into
        # every trajectory. litellm reads ANTHROPIC_API_KEY from the environment itself.
        super().__init__(
            model_name=w["model"],
            model_kwargs={"temperature": w["temperature"], "max_tokens": w["max_output_tokens"]},
            set_cache_control="default_end" if w.get("prompt_caching") else None,
            cost_tracking="ignore_errors",           # the ledger prices calls from our table
            observation_template=templates.observation,
            format_error_template=templates.format_error,
        )


Script = list[str | Callable[[list[dict]], str]]


class ScriptedModel:
    """Replays a list of bash commands (or functions of the history returning one).

    When the script runs out it submits. Token usage is simulated from message
    lengths (~4 chars/token, with the previous prompt counted as a cache read), so
    the ledger's bookkeeping is exercised with non-zero numbers.
    """

    def __init__(self, script: Script, templates: hconfig.Templates):
        self.script = list(script)
        self.templates = templates
        self.config = {"model_name": FAKE_MODEL}
        self.n_queries = 0
        self._last_prompt_tokens = 0

    def query(self, messages: list[dict], **kwargs) -> dict:
        item = self.script[self.n_queries] if self.n_queries < len(self.script) else "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"
        command = item(messages) if callable(item) else item
        self.n_queries += 1
        call_id = f"call_fake_{self.n_queries}"
        prompt_tokens = sum(len(json.dumps(m.get("content") or "")) for m in messages) // 4
        cache_read = min(self._last_prompt_tokens, prompt_tokens)
        self._last_prompt_tokens = prompt_tokens
        usage = {"prompt_tokens": prompt_tokens, "completion_tokens": 20 + len(command) // 4,
                 "cache_read_input_tokens": cache_read,
                 "cache_creation_input_tokens": prompt_tokens - cache_read}
        return {
            "role": "assistant",
            "content": f"(scripted step {self.n_queries})",
            "tool_calls": [{"id": call_id, "type": "function",
                            "function": {"name": "bash", "arguments": json.dumps({"command": command})}}],
            "extra": {"actions": [{"command": command, "tool_call_id": call_id}],
                      "response": {"usage": usage}, "cost": 0.0, "timestamp": time.time()},
        }

    def format_message(self, **kwargs) -> dict:
        return kwargs

    def format_observation_messages(self, message: dict, outputs: list[dict],
                                    template_vars: dict | None = None) -> list[dict]:
        return format_toolcall_observation_messages(
            actions=message.get("extra", {}).get("actions", []), outputs=outputs,
            observation_template=self.templates.observation, template_vars=template_vars)

    def get_template_vars(self, **kwargs) -> dict[str, Any]:
        return dict(self.config)

    def serialize(self) -> dict:
        return {"info": {"config": {"model": self.config, "model_type": f"{__name__}.ScriptedModel"}}}


def make_model(cfg: dict, templates: hconfig.Templates, script: Script | None = None):
    if cfg["worker"]["model"] == FAKE_MODEL:
        return ScriptedModel(script or [], templates)
    if script is not None:
        raise ValueError("a script was given but the configured worker is a real model")
    return WorkerModel(cfg, templates)
