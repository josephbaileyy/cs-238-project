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

Per-run caps alone don't bound total spend: running the runner again starts a new
run with a fresh run ledger. So every paid call is also checked against, and
appended to, a SpendLog shared by all invocations (team decision, Nov 2). The API
key's Console spend limit is only the backstop.
"""

from __future__ import annotations

import fcntl
import json
import threading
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
    cache_write: int = 0    # all cache writes (5-minute + 1-hour)
    cache_read: int = 0
    output: int = 0
    cache_write_1h: int = 0  # the 1-hour part of cache_write (should stay 0: we only send 5-minute markers)

    @property
    def prompt(self) -> int:
        return self.input + self.cache_write + self.cache_read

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
    # 5-minute vs 1-hour split: litellm puts it in prompt_tokens_details.cache_creation_token_details,
    # Anthropic's raw usage in cache_creation. We only send 5-minute markers, so 1h should be 0.
    split = details.get("cache_creation_token_details") or u.get("cache_creation") or {}
    write_1h = split.get("ephemeral_1h_input_tokens") or 0
    return Usage(input=uncached, cache_write=cache_write, cache_read=cache_read,
                 output=u.get("completion_tokens") or 0, cache_write_1h=write_1h)


RATE_KEYS = ("input", "cache_write", "cache_read", "output")


def tiers(entry: dict) -> list[dict]:
    """A price entry is either flat rates or {"tiers": [{up_to_prompt_tokens, rates...}, ...]}.

    Some models price a whole request by its prompt size (Haiku 5.5 charges prompts over
    100k tokens at higher rates, cache reads and writes included). Tiers are in ascending
    order; the last one has no limit.
    """
    if "tiers" not in entry:
        return [dict(entry, up_to_prompt_tokens=None)]
    ts = entry["tiers"]
    assert ts and all(t.get("up_to_prompt_tokens") for t in ts[:-1]) and not ts[-1].get("up_to_prompt_tokens"), \
        "tiers need ascending limits and an unlimited last tier"
    return ts


def rates_for(entry: dict, prompt_tokens: int) -> dict:
    for t in tiers(entry):
        if t.get("up_to_prompt_tokens") is None or prompt_tokens <= t["up_to_prompt_tokens"]:
            return t
    raise AssertionError("unreachable")


def price(usage: Usage, entry: dict) -> float:
    """cache_write is priced at the 5-minute rate, except its 1-hour part (cache_write_1h rate)."""
    rates = rates_for(entry, usage.prompt)
    if usage.cache_write_1h and "cache_write_1h" not in rates:
        raise ValueError("1-hour cache writes were billed but the config has no cache_write_1h price")
    write_5m = usage.cache_write - usage.cache_write_1h
    per_m = (usage.input * rates["input"] + write_5m * rates["cache_write"]
             + usage.cache_write_1h * rates.get("cache_write_1h", 0.0)
             + usage.cache_read * rates["cache_read"] + usage.output * rates["output"])
    return per_m / 1e6


class SpendLog:
    """Spend across ALL runner invocations, checked before every paid call.

    The file lives in the repo (default spend/ledger.jsonl), not in the cache: the
    cloud workspace can be reclaimed, and the record has to survive it. Commit it
    together with each run's data. While a runner is alive it holds an exclusive
    lock, so two runners can't both pass a check against the same remaining budget.
    """

    def __init__(self, path: Path, *, max_total_calls: int, max_total_cost_usd: float):
        self.path = path
        self.max_total_calls = max_total_calls
        self.max_total_cost_usd = max_total_cost_usd
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = open(path.with_name(path.name + ".lock"), "w")
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self._lock.close()
            raise RuntimeError(f"another runner holds {path}.lock; run one paid runner at a time")
        self.entries = [json.loads(l) for l in path.read_text().splitlines() if l] if path.exists() else []

    @property
    def calls(self) -> int:
        return len(self.entries)

    @property
    def cost(self) -> float:
        return sum(e["cost_usd"] for e in self.entries)

    def check(self, worst_case_usd: float) -> None:
        if self.calls + 1 > self.max_total_calls:
            raise BudgetExceeded(f"cumulative call cap reached ({self.calls}/{self.max_total_calls}) "
                                 f"across all runs in {self.path}")
        if self.cost + worst_case_usd > self.max_total_cost_usd:
            raise BudgetExceeded(f"cumulative cost cap: ${self.cost:.4f} spent across all runs, next call "
                                 f"could cost up to ${worst_case_usd:.4f}, cap ${self.max_total_cost_usd:.2f}")

    def append(self, entry: dict) -> None:
        with self.path.open("a") as f:
            f.write(json.dumps(entry) + "\n")
        self.entries.append(entry)

    def close(self) -> None:
        fcntl.flock(self._lock, fcntl.LOCK_UN)
        self._lock.close()


class SharedSpendLog(SpendLog):
    """One SpendLog shared by several task threads in one process (harness/swepro.py batch).

    The file lock still keeps other processes out. Within the process, check() reserves
    the call's worst case until that thread records it, so concurrent checks can't all
    pass against the same remaining budget: the caps hold exactly as with one runner.
    """

    def __init__(self, path: Path, *, max_total_calls: int, max_total_cost_usd: float):
        super().__init__(path, max_total_calls=max_total_calls, max_total_cost_usd=max_total_cost_usd)
        self._mu = threading.Lock()
        self._reserved: dict[int, float] = {}

    def check(self, worst_case_usd: float) -> None:
        with self._mu:
            self._reserved.pop(threading.get_ident(), None)   # a call that never got recorded
            n, usd = len(self._reserved), sum(self._reserved.values())
            if self.calls + n + 1 > self.max_total_calls:
                raise BudgetExceeded(f"cumulative call cap reached ({self.calls} + {n} in flight"
                                     f"/{self.max_total_calls}) across all runs in {self.path}")
            if self.cost + usd + worst_case_usd > self.max_total_cost_usd:
                raise BudgetExceeded(f"cumulative cost cap: ${self.cost:.4f} spent + ${usd:.4f} in flight, next "
                                     f"call could cost up to ${worst_case_usd:.4f}, cap ${self.max_total_cost_usd:.2f}")
            self._reserved[threading.get_ident()] = worst_case_usd

    def append(self, entry: dict) -> None:
        with self._mu:
            super().append(entry)
            self._reserved.pop(threading.get_ident(), None)

    def close(self) -> None:
        """Task runs call close() when they finish; the batch keeps the lock until release()."""

    def release(self) -> None:
        super().close()


class Ledger:
    def __init__(self, path: Path, *, model: str, prices: dict, max_calls: int,
                 max_cost_usd: float, max_output_tokens: int, spend: SpendLog | None = None):
        if model not in prices:
            raise BudgetExceeded(f"no price entry for {model!r} in the config; refusing to run unpriced")
        self.path = path
        self.model = model
        self.rates = prices[model]
        self.max_calls = max_calls
        self.max_cost_usd = max_cost_usd
        self.max_output_tokens = max_output_tokens
        self.spend = spend
        if not self.is_free and spend is None:
            raise BudgetExceeded("a priced model needs the cumulative SpendLog; refusing to run without it")
        self.entries: list[dict] = []
        if path.exists():
            self.entries = [json.loads(line) for line in path.read_text().splitlines() if line]

    @property
    def is_free(self) -> bool:
        return all(t[k] == 0 for t in tiers(self.rates) for k in RATE_KEYS)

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

    @staticmethod
    def prompt_chars(messages: list[dict]) -> int:
        return sum(len(json.dumps(m.get("content") or "")) + len(json.dumps(m.get("tool_calls") or []))
                   for m in messages)

    def tokens_per_char(self) -> float:
        """Assumed prompt tokens per character: the default bound, or the worst ratio
        actually billed so far plus 10% if that is higher. Unusual content (non-ASCII,
        base64 dumps) tokenizes more densely than code, and this keeps the estimate an
        upper bound once it has been seen."""
        seen = [(e["input"] + e["cache_write"] + e["cache_read"] - PROMPT_OVERHEAD_TOKENS) / e["prompt_chars"]
                for e in self.entries if e.get("prompt_chars")]
        return max([1 / CHARS_PER_TOKEN_LOWER_BOUND] + [1.1 * r for r in seen])

    def worst_case_cost(self, messages: list[dict]) -> float:
        prompt_tokens = self.prompt_chars(messages) * self.tokens_per_char() + PROMPT_OVERHEAD_TOKENS
        top = tiers(self.rates)[-1]   # worst case: the most expensive tier
        worst_rate = max(top["input"], top["cache_write"])
        return (prompt_tokens * worst_rate + self.max_output_tokens * top["output"]) / 1e6

    def check(self, messages: list[dict]) -> None:
        """Raise BudgetExceeded if the next call could push us past a cap."""
        self._pending_chars = self.prompt_chars(messages)
        if self.is_free:
            return  # the scripted test model costs nothing and needs no cap
        if self.calls + 1 > self.max_calls:
            raise BudgetExceeded(f"call cap reached ({self.calls}/{self.max_calls})")
        worst = self.worst_case_cost(messages)
        if self.cost + worst > self.max_cost_usd:
            raise BudgetExceeded(
                f"cost cap: spent ${self.cost:.4f}, next call could cost up to ${worst:.4f}, "
                f"cap ${self.max_cost_usd:.2f}")
        self.spend.check(worst)

    def record(self, *, usage: Usage, run_id: str, task_id: str, branch: str, step: int,
               latency_s: float) -> dict:
        entry = {"ts": time.time(), "run_id": run_id, "task_id": task_id, "branch": branch,
                 "step": step, "model": self.model, **asdict(usage), "prompt_tokens": usage.prompt,
                 "prompt_chars": getattr(self, "_pending_chars", 0),
                 "cost_usd": round(price(usage, self.rates), 8), "latency_s": round(latency_s, 3)}
        with self.path.open("a") as f:
            f.write(json.dumps(entry) + "\n")
        self.entries.append(entry)
        if not self.is_free:
            self.spend.append(entry)
        return entry
