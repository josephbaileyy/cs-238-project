# RefactorBench feasibility probe (Nov 2, 2026)

**Short version:** we ran a cheap model on 5 real RefactorBench tasks. Running it is cheap (about 13 cents in total). Most tasks were solved in the first round, so with the base prompts we're below the 30–70% failure-rate target in the scope decisions. 2 of the 5 "failures" were problems with the evaluation, not with the model.

> **AI disclosure.** Claude Code wrote, ran and analyzed this probe, including `harness.py`, at Mohammed's request. It is exploration to inform the kickoff decisions, not course submission code. Don't build on `harness.py` directly: the real harness is mini-SWE-agent (#6). (Course policy, checked Nov 2 on aa228.stanford.edu: for the final project, AI-generated code may be used directly as long as we review it, test it and understand it. The hand-typing rule applies only to Projects 0–3. Written work must be in our own words, and the report needs an AI disclosure statement.)

## Why we ran it

The toy pilot never produced a stuck agent, so it said nothing about recovery. Before building the real harness, we wanted to know:
1. Do real RefactorBench tasks produce natural failures at checkpoints?
2. What does one task cost?
3. Are the RefactorBench checkers trustworthy?

## What we ran

| | |
|---|---|
| Tasks | 5 `requests_refactor` tasks, chosen by a rule before running (the 3 in `pilot/NEXT_DATASET.md` plus the 2 file-moving tasks). **Base** prompt variant, not lazy. |
| Worker | Claude Haiku through the `claude` CLI. It could only read and edit files inside a throwaway copy of the repo and run `pytest`: no web, no subagents. |
| Schedule | Up to 3 rounds per task, with a git checkpoint after each. Later rounds are "continue" in the same conversation. No reset, rollback or restart branches yet. 1 run per task. |
| Acceptance | The RefactorBench checker (hidden from the worker) **and** the repo's own 606-test suite no worse than the unmodified repo. The unmodified repo already fails 4 TLS-certificate tests because of the local machine's setup, and these count as baseline. |

The plan was written before any runs: [PROTOCOL.md](PROTOCOL.md). Changes made afterwards are listed at the bottom of that file.

## Results

| Task | After round 1 | Final | Tokens (all) | Output tokens |
|---|---|---|---|---|
| add-log-parameter-resolve-proxies | ✅ accepted | ✅ | 210k | 4.7k |
| new-cookie-utils-class | ❌ **package wouldn't import**, test imports not updated | ✅ after round 2 (continue) | 1.24M | 24.6k |
| split-warnings-exceptions | ✅ accepted (worker hadn't stopped yet) | ✅ | 536k | 12.6k |
| add-log-parameter-get-encoding-from-headers | ⚠️ tests pass, checker fails | **checker contradicts task** | 306k | 5.9k |
| move-hooks-sessions | ⚠️ tests pass, checker fails | **our harness couldn't delete a file** | 117k | 1.2k |

The total for the final runs is about 2.4M tokens, with about 49k output tokens and $0.13 reported cost. The two discarded `move-hooks-sessions` attempts used about 1M more tokens.

Manual checks: every accepted run ran all 606 tests, with none deleted or skipped. Every "I'm done" claim was genuine. The test-file edits were import updates.

### What each failure actually was
- **Cookie, round 1: a genuine natural failure.** Halfway through the refactor the package no longer imported. Continuing fixed it in round 2. This is the kind of checkpoint the toy pilot never produced.
- **get-encoding: a checker bug.** The task says "all the other files *except tests* should have log=True", so the tests should be left alone. The checker requires `tests/test_utils.py` to call `log=False`. The worker's reading is reasonable.
- **move-hooks: a harness bug, not fixable through the CLI.** The worker did the refactor but couldn't delete `hooks.py`. The CLI's permission layer blocked `rm` in 3 attempts, even with an allow rule. Two earlier attempts are kept in `runs/_v1_*` and `runs/_v2_*`.
- **split-warnings: a wasted continue.** It was already accepted after round 1, but the worker hadn't declared itself done, so round 2 spent 103k tokens confirming. The "stop on visible-test pass" baseline would have saved this.

## What this means for our scope decisions

| Scope decision (README) | What the probe says |
|---|---|
| **Lazy prompt variant** | ✅ Lazy prompts exist for all 10 `requests` tasks and all 6 Flask tasks that have checkers. Base prompts gave only 1 genuine failure in 5 tasks, so the switch to lazy looks necessary. ⚠️ Lazy prompts drop details the checkers still require. Lazy `move-hooks-sessions` no longer says to delete `hooks.py`, but its checker requires that. Lazy `new-cookie-utils-class` drops the list of functions. We'll need to decide what counts as correct for each lazy task. |
| **Base failure rate 30–70%** | The base prompts with Haiku came in below that: 1 genuine failure in 5 tasks, recovered by continuing. Check this again with lazy prompts before changing the worker. |
| **Compute: hard cap OPEN** | Cost is not the constraint. It's about 0.2–1.2M tokens per task, and cents per task on Haiku. The 384-branch plan looks affordable. Price it with the chosen provider. |
| **Cost: raw tokens and price-weighted** | About 90% of tokens are cache reads, so the two measures will differ a lot. Logging input, cached input and output separately (already decided) is essential. |
| **Harness: mini-SWE-agent; isolation OPEN** | Use ordinary shell access inside a real isolated workspace, rather than permission rules: those blocked a legitimate `rm`. Enforce the step cap in the harness: the CLI's `--max-turns` was approximate, and its step and denial counts didn't match the transcripts. |
| **Benchmark (#4/#5)** | Audit every checker against its task text and a reference solution before collecting data. 1 of 5 contradicts its task, and more may under lazy prompts. |

## Not covered
- No reset, rollback or restart branches.
- 1 repetition per task.
- No Flask tasks.
- No lazy prompts.
- No reference solutions checked.
- No SWE-bench, since Docker wasn't running.

## Files
- `PROTOCOL.md`: the pre-run plan, with the changes made afterwards listed at the bottom.
- `harness.py`: the probe harness (AI-written; for reference only).
- `runs/baseline.json`: test-suite and checker results on the unmodified repo.
- `runs/<task>/checkpoints.json`: per-checkpoint results, token usage and the worker's final message.
- `runs/<task>/worker_N.json`: the raw CLI output for each round.
- `runs/<task>/checkpoint_N.patch`: the worker's code change at each checkpoint, compared to the unmodified repo.

To re-run it, `harness.py` expects the following next to its own folder: a RefactorBench clone at `../ext/rb` (pinned to commit 210b2d1), a copy of `repositories/requests_refactor` at `../base`, and a venv at `../venv` with `pytest<9 pytest-httpbin==2.0.0 httpbin~=0.10.0 trustme PySocks`.
