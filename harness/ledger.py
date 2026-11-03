"""Per-call token ledger with prospective budget caps (issue #6).

Every model call, real or fake, appends one JSON line to ledger.jsonl:
uncached input, cache-write, cache-read and output tokens kept separate (README:
report raw tokens and price-weighted cost; the probe found ~90% of tokens were
cache reads, so the split matters), plus the price-weighted cost.

Before each call, `check()` estimates the worst case for that call (whole prompt
billed at the dearer of the uncached and cache-write rates, plus a full
max_output_tokens reply) and raises BudgetExceeded if spending it could cross a
cap. The caps are therefore never exceeded, only approached. The ledger reloads
its file on start, so restarting a run keeps counting from where it stopped.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

CHARS_PER_TOKEN_LOWER_BOUND = 2.5   # conservative: real text is ~3-4 chars/token
PROMPT_OVERHEAD_TOKENS = 2000       # tool schema, message framing


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class Usage:
    input: int = 0          # uncached input tokens
    cache_write: int = 0
    cache_read: int = 0
    output: int = 0

    @property
    def total(self) -> int:
        return self.input + self.cache_write + self.cache_read + self.output


def usage_from_response(response: dict) -> Usage:
    """Split a litellm response's usage into our four counts.

    For Anthropic models litellm reports prompt_tokens = uncached + cache write +
    cache read, with cache_creation_input_tokens and cache_read_input_tokens (or
    prompt_tokens_details.cached_tokens) alongside. VERIFY on the first real call of
    the dry run against the raw Anthropic usage; a negative uncached count raises
    rather than being logged quietly.
    """
    u = response.get("usage") or {}
    details = u.get("prompt_tokens_details") or {}
    cache_read = u.get("cache_read_input_tokens") or details.get("cached_tokens") or 0
    cache_write = u.get("cache_creation_input_tokens") or 0
    prompt = u.get("prompt_tokens") or 0
    uncached = prompt - cache_read - cache_write
    if uncached < 0:
        raise ValueError(f"inconsistent usage (prompt < cached): {u}")
    return Usage(input=uncached, cache_write=cache_write, cache_read=cache_read,
                 output=u.get("completion_tokens") or 0)


def price(usage: Usage, rates: dict) -> float:
    per_m = (usage.input * rates["input"] + usage.cache_write * rates["cache_write"]
             + usage.cache_read * rates["cache_read"] + usage.output * rates["output"])
    return per_m / 1e6


class Ledger:
    def __init__(self, path: Path, *, model: str, prices: dict, max_calls: int,
                 max_cost_usd: float, max_output_tokens: int):
        if model not in prices:
            raise BudgetExceeded(f"no price entry for {model!r} in the config; refusing to run unpriced")
        self.path = path
        self.model = model
        self.rates = prices[model]
        self.max_calls = max_calls
        self.max_cost_usd = max_cost_usd
        self.max_output_tokens = max_output_tokens
        self.entries: list[dict] = []
        if path.exists():
            self.entries = [json.loads(line) for line in path.read_text().splitlines() if line]

    @property
    def is_free(self) -> bool:
        return all(self.rates[k] == 0 for k in ("input", "cache_write", "cache_read", "output"))

    @property
    def calls(self) -> int:
        return len(self.entries)

    @property
    def cost(self) -> float:
        return sum(e["cost_usd"] for e in self.entries)

    def totals(self) -> dict:
        keys = ("input", "cache_write", "cache_read", "output")
        out = {k: sum(e[k] for e in self.entries) for k in keys}
        out.update(calls=self.calls, cost_usd=round(self.cost, 6))
        return out

    def worst_case_cost(self, messages: list[dict]) -> float:
        chars = sum(len(json.dumps(m.get("content") or "")) + len(json.dumps(m.get("tool_calls") or []))
                    for m in messages)
        prompt_tokens = chars / CHARS_PER_TOKEN_LOWER_BOUND + PROMPT_OVERHEAD_TOKENS
        worst_rate = max(self.rates["input"], self.rates["cache_write"])
        return (prompt_tokens * worst_rate + self.max_output_tokens * self.rates["output"]) / 1e6

    def check(self, messages: list[dict]) -> None:
        """Raise BudgetExceeded if the next call could push us past a cap."""
        if self.is_free:
            return  # the scripted test model costs nothing and needs no cap
        if self.calls + 1 > self.max_calls:
            raise BudgetExceeded(f"call cap reached ({self.calls}/{self.max_calls})")
        worst = self.worst_case_cost(messages)
        if self.cost + worst > self.max_cost_usd:
            raise BudgetExceeded(
                f"cost cap: spent ${self.cost:.4f}, next call could cost up to ${worst:.4f}, "
                f"cap ${self.max_cost_usd:.2f}")

    def record(self, *, usage: Usage, run_id: str, task_id: str, branch: str, step: int,
               latency_s: float) -> dict:
        entry = {"ts": time.time(), "run_id": run_id, "task_id": task_id, "branch": branch,
                 "step": step, "model": self.model, **asdict(usage),
                 "cost_usd": round(price(usage, self.rates), 8), "latency_s": round(latency_s, 3)}
        with self.path.open("a") as f:
            f.write(json.dumps(entry) + "\n")
        self.entries.append(entry)
        return entry
