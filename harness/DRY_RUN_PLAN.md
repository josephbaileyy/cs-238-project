# Dry-run plan for #8 (approved with changes, Nov 3). Nothing has been run.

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

| Stage | What | Max calls | Tokens (central / high) | Haiku 5.5 | Haiku 4.5 | Sonnet 5.5 | Calls > 100k (high) |
|---|---|---:|---:|---:|---:|---:|---:|
| 0 | Smoke test: 1 call, then 1 base trajectory on one dev task | 21 | 0.5M / 0.8M | $0.02 / $0.03 | $0.17 / $0.29 | $0.30 / $0.51 | 0% |
| 1 | Variant comparison (#8): 10 dev tasks × {base, lazy-plus-names} × 3 base trajectories, `--base-only` | 1,200 | 31M / 50M | $1.00 / $1.69 | $10.01 / $16.88 | $17.29 / $29.36 | 0% |
| 2 | Go/no-go branches: all 10 dev tasks, chosen variant, full branching (220 calls each) | 2,200 | 62M / 100M | $2.22 / $4.99 | $22.17 / $37.26 | $39.12 / $66.07 | 6.8% of calls, 31.8% of Haiku 5.5 cost |
| | **Total #8** | **3,421** | **93M / 151M** | **$3.23 / $6.71** | **$32.35 / $54.43** | **$56.70 / $95.94** | 4.4% of calls, 23.6% of cost |

*Corrected Nov 3 (after approval):* the first version of `estimate.py` counted each reply's output twice when computing where a branch's prompt starts. Fixing it raised the central Haiku 5.5 total slightly ($3.16 → $3.23) and lowered the high one ($9.24 → $6.71), because in the high case prompts now reach the 100k tier later. The approved caps are unchanged and now have more headroom.

About 85–86% of the tokens are cache reads, which is why raw tokens and price-weighted cost differ so much (README: report both). In the high scenario, the last calls of continue branches from step 20 pass 100k tokens and are billed at Haiku 5.5's higher tier: 4.4% of calls but 23.6% of the cost. Every stage report gives the measured fraction and cost share (team request, Nov 3).

Stage 2 runs all 10 dev tasks, so no task is picked by its stage-1 outcome. Stage 2 can't start until the team has picked the variant from stage 1.

## Proposed caps (Haiku 5.5)

They were set at about 1.5× the original high estimate and are about 2.2× the corrected one, so a normal run won't hit them. Under the high scenario the ledger's per-call worst case near the cap is about $0.11.

| Config key | Value | Why |
|---|---:|---|
| `max_calls` (per run = one task) | 230 | bound is 220 (`--plan`) |
| `max_cost_usd` (per run) | $1.50 | high estimate $0.50 per task |
| `max_total_calls` (cumulative, `spend/ledger.jsonl`) | 3,500 | bound is 3,421 |
| `max_total_cost_usd` (cumulative) | **$15** | high estimate $6.71 |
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
2. **Stage 1 runs only on the team's go-ahead.** Report the failure rate at each checkpoint, per variant (held-out fail under the fixed and the original checker, visible pass, early submissions). The team picks the variant.
3. **Only after the variant is chosen, run stage 2**, then make the go/no-go call (#8): do natural unsolved checkpoints occur, and do actions lead to different outcomes? Inspect failed checkpoints by hand first.

## Wall time (rough; model latency unmeasured)

Assume about 4–8 s per call including the command, plus grading. From `validation.json`, grading takes about 4–21 s visible and 4–21 s held-out per state.
- Stage 1: about 1.5–3 h of calls + about 40 min grading.
- Stage 2: about 2.5–5 h + about 2 h grading.

Only one paid runner can hold the spend lock, so runs are sequential: **about 6–10 hours in total**, which fits before Nov 11 if stage 0 runs by about Nov 7.

## Cache TTL matches the configured price (team question 5)

The harness sends only `{"type": "ephemeral"}` cache markers (mini-SWE-agent's `default_end`), with no `ttl`. Per Anthropic's [prompt-caching docs](https://platform.claude.com/docs/en/build-with-claude/prompt-caching), that is the **5-minute** cache. litellm 1.106.6 also reduces every marker to its `type`, so a `ttl` could not reach the API anyway. The config's `cache_write` price is therefore the 5-minute write price ($0.125/M for Haiku 5.5), which is correct.

As a guard, the ledger reads the 5-minute/1-hour split litellm passes through (`prompt_tokens_details.cache_creation_token_details`) and prices any 1-hour writes at the 1-hour rate (`cache_write_1h`). Stage 0 then checks that there are none.

## How to run (once approved and the key is set)

```sh
git checkout -b pilot-runs origin/main                 # run data is committed here, never on main
# set the approved caps in harness/config/pilot.toml [budget] (only when the key is available):
#   max_calls = 230   max_cost_usd = 1.50   max_total_calls = 3500   max_total_cost_usd = 15.0
export ANTHROPIC_API_KEY=...                           # environment only; never written anywhere
~/.cache/cs238/venvs/harness/bin/python -m harness.pilot stage0 --approved-plan
#   -> runs/stage0/REPORT.md; STOP and report (gate 1)
~/.cache/cs238/venvs/harness/bin/python -m harness.pilot stage1 --approved-plan             # only on the team's go-ahead
~/.cache/cs238/venvs/harness/bin/python -m harness.pilot stage2 --approved-plan --variant <chosen>   # after the variant decision
```

The driver enforces the gates: stage 1 needs the stage-0 report, and stage 2 needs the stage-1 report plus `--variant`. Each stage ends by writing its report and stopping. After **every run** it commits that run's data together with `spend/ledger.jsonl` and pushes. It never retries a run that stopped early. `--fake` runs any stage with the scripted model, at no cost.

## Built since approval (no calls)

- `harness/pilot.py`: the stage driver above.
- `harness/pilot_report.py`: the report template for every stage. It includes the fraction of calls with prompts over 100k tokens and their cost share (team request), and the 1-hour write check.
- Primary stop baseline = submitted AND visible pass, with the naive version kept as a labeled reference (PR #26).

## Was "still to build" (now done)

- ~~A driver that runs a list of (task, variant, repeat) sequentially and commits `spend/ledger.jsonl` after each run~~ (`harness/pilot.py`).
- ~~`pilot_report.py`: failure rates per checkpoint and variant; outcome differences between actions; failed checkpoints for hand inspection~~ (`harness/pilot_report.py`).
- Done in this PR: tiered prices, `--base-only` mode, and the candidate price entries (caps still 0).

## Risks

- **The >100k tier:** if real prompts grow faster than the high scenario, more calls are billed at 5×. The ledger prices them correctly and the caps hold. Possible mitigation (not proposed yet): a lower `step_cap` or tighter observation truncation.
- **Prices are a snapshot** from Nov 3; re-check on the day of the run.
- **Cache TTL:** the estimate assumes no cross-branch cache hits, so if anything it overestimates.
- **litellm support for `claude-haiku-5-5`** and its usage mapping are unverified until stage 0.

## Decisions (team, Nov 3)

1. Plan approved with changes. The primary stop baseline requires submission and a visible pass; the naive version is a labeled reference.
2. Every stage report gives the fraction of calls with prompts over 100k tokens and their cost share; real pricing stays as it is.
3. Gates: run stage 0 only, report, and wait. Stage 1 runs on the team's go-ahead and reports base vs. lazy-plus-names failure rates per checkpoint, then waits for the variant choice. Stage 2 runs only after that.
4. Caps approved: per run 230 calls / $1.50; cumulative 3,500 calls / $15. Andres's key will have a $20 Console limit. The caps go into the config only once the key is available, and `spend/ledger.jsonl` is committed after every run.
5. Cache TTL confirmed as 5 minutes, matching the configured cache-write price (section above).

## Deviation (Nov 9)

Stage 0's first attempt stopped before any API call ($0 spent): litellm refused `temperature = 0.6` because Claude Haiku 5.5 accepts only `temperature = 1`. The team chose to keep Haiku 5.5 at temperature 1 rather than switch to Haiku 4.5 (about 10× the cost, which would need new caps and re-approval). Costs and caps are unchanged. Repeats will vary somewhat more than planned; the stage 1 failure rates show whether this matters.

