# Dry-run plan for #8 (proposal, Nov 3). Nothing has been run.

AI-prepared (Claude) for the team to approve or change. All numbers come from `python3 harness/estimate.py`, which calls nothing. **No model call happens until the team approves this plan, Andres provides the key, and the caps below are set in `harness/config/pilot.toml`.**

## Candidate workers and prices

Only `api.anthropic.com` is reachable from this workspace, so the candidates are Anthropic models. Prices are in USD per million tokens, from the [pricing page](https://platform.claude.com/docs/en/about-claude/pricing) fetched 2026-11-03, and are stored with that source in `pilot.toml`:

| Model (API ID) | Role | Input | Cache write (5 min) | **Cache read** | Output |
|---|---|---:|---:|---:|---:|
| `claude-haiku-5-5`, prompt ≤ 100k | provisional worker | 0.10 | 0.125 | **0.01** | 0.50 |
| `claude-haiku-5-5`, prompt > 100k | (whole request) | 0.50 | 0.625 | **0.05** | 2.50 |
| `claude-haiku-4-5-20251001` | "weaker worker" fallback (go/no-go) | 1.00 | 1.25 | **0.10** | 5.00 |
| `claude-sonnet-5-5` | stronger reference | 2.00 | 2.50 | **0.10** | 10.00 |

Haiku 3.5 has been retired ([deprecations page](https://platform.claude.com/docs/en/about-claude/model-deprecations)), so Haiku 4.5 is the only older Haiku left. The ledger now prices Haiku 5.5's two tiers per request, and its worst-case pre-call check assumes the top tier.

## Token model

Each step resends the whole history. Call *i* of a segment has a prompt of start + *i*·growth tokens. Each call reads the previous prompt from the cache and writes the new tail, and **each branch's first call is assumed cold** (whole prompt written), which is pessimistic. Every branch is assumed to use all 10 steps.

| Scenario | Initial prompt | Growth per step | Output per step | Reset adds |
|---|---:|---:|---:|---:|
| central | 1.5k | 2.5k | 600 | 4k |
| high | 2.5k | 4.0k | 1.1k | 8k |

These are calibrated on Mohammed's Haiku probe (PR #20): median growth was about 2.4k/turn (0.9–4.1k), output about 600/turn (max about 1.1k), and 85–97% of prompt tokens were cache reads. The initial prompt is measured from our templates at about 1.1k tokens.

**Cross-check:** the probe reported $0.13 for about 2.4M tokens. At Haiku 5.5 rates that usage costs roughly $0.07–0.13 (5-minute vs 1-hour cache writes); at Haiku 4.5 rates it would be about $0.70.

## Stages

| Stage | What | Max calls | Tokens (central / high) | Haiku 5.5 | Haiku 4.5 | Sonnet 5.5 |
|---|---|---:|---:|---:|---:|---:|
| 0 | Smoke test: 1 call, then 1 base trajectory on one dev task | 21 | 0.5M / 0.8M | $0.02 / $0.03 | $0.16 / $0.27 | $0.27 / $0.46 |
| 1 | Variant comparison (#8): 10 dev tasks × {base, lazy-plus-names} × 3 base trajectories, `--base-only` | 1,200 | 31M / 50M | $0.92 / $1.54 | $9.22 / $15.43 | $15.64 / $26.35 |
| 2 | Go/no-go branches: all 10 dev tasks, chosen variant, full branching (220 calls each) | 2,200 | 68M / 112M | $2.22 / $7.67 | $22.21 / $37.34 | $38.50 / $64.93 |
| | **Total #8** | **3,421** | **100M / 163M** | **$3.16 / $9.24** | **$31.60 / $53.04** | **$54.41 / $91.74** |

About 88% of the tokens are cache reads, which is why raw tokens and price-weighted cost differ so much (README: report both). In the high scenario, prompts late in a trajectory pass 100k tokens and are billed at Haiku 5.5's higher tier. That is most of the gap between $3 and $9.

Stage 2 runs all 10 dev tasks, so no task is picked by its stage-1 outcome. Stage 2 can't start until the team has picked the variant from stage 1.

## Proposed caps (Haiku 5.5)

These are about 1.5× the **high** scenario, so a normal run won't hit them. Under the high scenario the ledger's per-call worst case near the cap is about $0.11.

| Config key | Value | Why |
|---|---:|---|
| `max_calls` (per run = one task) | 230 | bound is 220 (`--plan`) |
| `max_cost_usd` (per run) | $1.50 | high estimate $0.77 per task |
| `max_total_calls` (cumulative, `spend/ledger.jsonl`) | 3,500 | bound is 3,421 |
| `max_total_cost_usd` (cumulative) | **$15** | high estimate $9.24 |
| Console spend limit on Andres's key | **≥ $20** | must sit above the cumulative cap (backstop) |

Stage 0 runs with per-run caps of 21 calls and $0.25.

Switching to Haiku 4.5 would need new caps (about $80 cumulative) and a new approval. Sonnet 5.5 isn't proposed as the worker; it's listed for comparison.

## Gates

1. **After stage 0, stop and report** before anything else runs:
   - litellm's usage fields match Anthropic's raw usage (`ledger.usage_from_response`)
   - cache reads appear from call 2 on
   - the model ID works through litellm with prompt caching
   - the measured growth and output per step, compared with the estimate

   If measured spend is more than 1.5× the central estimate, re-plan.
2. **After stage 1**, report the failure rate at each checkpoint, per variant (held-out fail under the fixed and the original checker, visible pass, early submissions). The team picks the variant.
3. **After stage 2**, make the go/no-go call (#8): do natural unsolved checkpoints occur, and do actions lead to different outcomes? Inspect failed checkpoints by hand first.

## Wall time (rough; model latency unmeasured)

Assume about 4–8 s per call including the command, plus grading. From `validation.json`, grading takes about 4–21 s visible and 4–21 s held-out per state.
- Stage 1: about 1.5–3 h of calls + about 40 min grading.
- Stage 2: about 2.5–5 h + about 2 h grading.

Only one paid runner can hold the spend lock, so runs are sequential: **about 6–10 hours in total**, which fits before Nov 11 if stage 0 runs by about Nov 7.

## Still to build before stages 1–2 (no calls)

- A driver that runs a list of (task, variant, repeat) sequentially in one process and commits `spend/ledger.jsonl` after each run.
- `pilot_report.py`: failure rates per checkpoint and variant; outcome differences between actions; a sample of failed checkpoints for hand inspection.
- Done in this PR: tiered prices, `--base-only` mode, and the candidate price entries (caps still 0).

## Risks

- **The >100k tier:** if real prompts grow faster than the high scenario, more calls are billed at 5×. The ledger prices them correctly and the caps hold. Possible mitigation (not proposed yet): a lower `step_cap` or tighter observation truncation.
- **Prices are a snapshot** from Nov 3; re-check on the day of the run.
- **Cache TTL:** the estimate assumes no cross-branch cache hits, so if anything it overestimates.
- **litellm support for `claude-haiku-5-5`** and its usage mapping are unverified until stage 0.

## Decisions needed

1. Approve the stages and caps above (or change them).
2. Andres sets the key's Console limit (≥ $20 proposed) and provides `ANTHROPIC_API_KEY` as an environment variable only.
3. Confirm stage 2 on all 10 dev tasks with 3 repeats.
