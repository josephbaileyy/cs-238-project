"""Token and cost estimate for the #8 pilot. Calls nothing; pure arithmetic.

    python3 harness/estimate.py            # tables for every stage, model and scenario

Model of one trajectory segment (a base trajectory or one branch):
- Call i's prompt is start + i * growth tokens (the whole history is resent). `growth`
  is the TOTAL prompt increase per step (the previous reply plus the new observation),
  which is what the probe calibration measures.
- Caching as in mini-SWE-agent's "default_end" marker: each call reads the previous
  call's prompt from the cache and writes the increase. A segment's first call is
  assumed COLD, i.e. its whole prompt is a cache write. That's pessimistic: siblings
  started within 5 minutes would hit the cache.
- Output is `out` tokens per call (billed as output; it re-enters later prompts as part
  of `growth`). Every branch is assumed to use all its steps.
- Each call is priced at the tier its own prompt size falls in (Haiku 5.5 charges a
  whole request at higher rates above 100k prompt tokens).

Scenarios are calibrated on Mohammed's Haiku probe (PR #20): median prompt growth of
about 2.4k tokens per turn (range 0.9-4.1k), about 600 output tokens per turn (max
about 1.1k), and our measured initial prompt of about 1.1k tokens.
"""

from __future__ import annotations

from dataclasses import dataclass

# USD per million tokens. Source: platform.claude.com/docs/en/about-claude/pricing, fetched 2026-11-03.
# (5-minute cache writes; "cache_read" = cache hit/refresh.) Haiku 3.5 is retired (model-deprecations page).
MODELS = {
    "anthropic/claude-haiku-5-5": [
        (100_000, {"input": 0.10, "cache_write": 0.125, "cache_read": 0.01, "output": 0.50}),
        (None,    {"input": 0.50, "cache_write": 0.625, "cache_read": 0.05, "output": 2.50}),
    ],
    "anthropic/claude-haiku-4-5-20251001": [(None, {"input": 1.00, "cache_write": 1.25, "cache_read": 0.10, "output": 5.00})],
    "anthropic/claude-sonnet-5-5":         [(None, {"input": 2.00, "cache_write": 2.50, "cache_read": 0.10, "output": 10.00})],
}

SCENARIOS = {
    #            initial prompt, growth/step, output/step, extra tokens in a reset prompt (diff + test tail)
    "central": dict(p0=1_500, growth=2_500, out=600, reset_extra=4_000),
    "high":    dict(p0=2_500, growth=4_000, out=1_100, reset_extra=8_000),
}

SCHEDULE = dict(checkpoints=(10, 20), branch_steps=10, repeats=3)


@dataclass
class Totals:
    calls: int = 0
    input: int = 0
    cache_write: int = 0
    cache_read: int = 0
    output: int = 0
    over_100k: int = 0          # calls whose prompt exceeds 100k tokens (Haiku 5.5's higher tier)
    cost: dict = None           # model -> USD
    cost_over_100k: dict = None  # model -> USD spent on those calls

    @classmethod
    def empty(cls) -> "Totals":
        return cls(cost={m: 0.0 for m in MODELS}, cost_over_100k={m: 0.0 for m in MODELS})

    def add(self, other: "Totals", times: int = 1) -> None:
        for k in ("calls", "input", "cache_write", "cache_read", "output", "over_100k"):
            setattr(self, k, getattr(self, k) + times * getattr(other, k))
        for field in ("cost", "cost_over_100k"):
            for m, c in getattr(other, field).items():
                getattr(self, field)[m] += times * c

    @property
    def tokens(self) -> int:
        return self.input + self.cache_write + self.cache_read + self.output


def rates(model: str, prompt_tokens: int) -> dict:
    for limit, r in MODELS[model]:
        if limit is None or prompt_tokens <= limit:
            return r
    raise AssertionError


def segment(start: int, steps: int, s: dict) -> Totals:
    t = Totals.empty()
    prev = 0
    for i in range(steps):
        prompt = start + i * s["growth"]
        read, write = (prev, prompt - prev) if i else (0, prompt)   # first call cold
        prev = prompt
        t.calls += 1
        t.cache_read += read
        t.cache_write += write
        t.output += s["out"]
        t.over_100k += prompt > 100_000
        for m in MODELS:
            r = rates(m, prompt)
            c = (write * r["cache_write"] + read * r["cache_read"] + s["out"] * r["output"]) / 1e6
            t.cost[m] += c
            if prompt > 100_000:
                t.cost_over_100k[m] += c
    return t


def base_trajectory(s: dict, sched=SCHEDULE) -> Totals:
    return segment(s["p0"], max(sched["checkpoints"]), s)


def branches(s: dict, sched=SCHEDULE) -> Totals:
    """All rollout branches of one task, with the team's reuse rules (see harness/README.md)."""
    cp1, cp2 = sched["checkpoints"]
    n, R, g = sched["branch_steps"], sched["repeats"], s["growth"]
    p = lambda step: s["p0"] + step * g                 # prompt size after `step` base steps
    t = Totals.empty()
    t.add(segment(p(cp1), n, s), R - 1)                 # continue@cp1 (repeat 0 = base segment)
    t.add(segment(s["p0"] + s["reset_extra"], n, s), R)  # reset@cp1
    t.add(segment(s["p0"], n, s), R)                    # restart@cp1 (rollback@cp1 reuses it)
    t.add(segment(p(cp2), n, s), R)                     # continue@cp2
    t.add(segment(s["p0"] + s["reset_extra"], n, s), R)  # reset@cp2
    t.add(segment(p(cp1), n, s), R)                     # rollback@cp2 -> cp1 state
    t.add(segment(s["p0"], n, s), R)                    # restart@cp2
    return t


def stages(s: dict) -> dict[str, Totals]:
    one_call = segment(s["p0"], 1, s)
    base = base_trajectory(s)
    full_task = Totals.empty()
    full_task.add(base)
    full_task.add(branches(s))
    out = {}
    out["0 smoke: 1 call + 1 base trajectory"] = Totals.empty()
    out["0 smoke: 1 call + 1 base trajectory"].add(one_call)
    out["0 smoke: 1 call + 1 base trajectory"].add(base)
    out["1 variants: 10 dev x 2 variants x 3 base trajectories"] = Totals.empty()
    out["1 variants: 10 dev x 2 variants x 3 base trajectories"].add(base, 10 * 2 * 3)
    out["2 branches: 10 dev tasks, full branching"] = Totals.empty()
    out["2 branches: 10 dev tasks, full branching"].add(full_task, 10)
    total = Totals.empty()
    for v in out.values():
        total.add(v)
    out["TOTAL #8"] = total
    out["(per task, full branching)"] = full_task
    return out


def main() -> None:
    for name, s in SCENARIOS.items():
        print(f"\n=== scenario: {name} {s}")
        hdr = f"{'stage':55} {'calls':>6} {'Mtok':>6} {'read%':>6} " + " ".join(f"{m.split('/')[-1][:20]:>20}" for m in MODELS)
        print(hdr)
        for stage, t in stages(s).items():
            h = "anthropic/claude-haiku-5-5"
            print(f"{stage:55} {t.calls:6d} {t.tokens / 1e6:6.2f} {100 * t.cache_read / max(t.tokens, 1):5.0f}% "
                  + " ".join(f"{'$' + format(t.cost[m], '.2f'):>20}" for m in MODELS)
                  + f"   >100k: {100 * t.over_100k / t.calls:4.1f}% of calls, "
                    f"{100 * t.cost_over_100k[h] / max(t.cost[h], 1e-12):4.1f}% of Haiku 5.5 cost")
        peak = s["p0"] + 29 * s["growth"]   # last call of a continue branch from step 20
        print(f"largest prompt (step 30 continue): ~{peak / 1e3:.0f}k tokens"
              + ("  -> above Haiku 5.5's 100k tier" if peak > 100_000 else ""))


if __name__ == "__main__":
    main()
