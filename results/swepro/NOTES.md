# SWE-bench Pro hard tasks: collection and first results (Nov 28)

AI-assisted (Claude). The numbers are in `REPORT.md` (made by `python -m policies.report_nov25 --runs 'runs/swepro-hard/*' --supplements '' --out results/swepro ...`), `rollback_check.json` and `gold_check.json`. The interpretation below is a draft for the team.

## What was run

- **Tasks:** 24 dev tasks (`benchmark/swepro/hard30.csv`). The 5 held-out tasks have not been run.
- **Model:** Haiku 5.5, with the same schedule as stage 2:
  - decision points at steps 10 and 20 (or an earlier submit or exit);
  - 10-step branches, 3 repeats;
  - restart_full included;
  - 30-step cap, 4,096 output tokens.
- **Size and cost:** 720 graded outcomes. 5,180 calls and $4.48 for the completed tasks. About 1.4 more hours were lost to two network drops; those tasks were rerun from scratch.
- **Data:** `runs/swepro-hard/`. Earlier stages: a one-task trial (`runs/swepro-trial/`) and a base-only screen (`runs/swepro-screen/`).

## Is the environment sound? (checked Nov 28)

1. **Grading is sound.** On all 24 tasks the reference fix (`solution/gold_patch.diff`) passes held-out grading through our Docker pipeline, and the untouched repo fails it (`gold_check.json`, `benchmark/swepro/gold_check.py`). Across the 720 graded outcomes:
   - no held-out or visible grading run timed out or was killed;
   - no process ran out of memory;
   - no output contains the API key.
2. **"Nothing collected" (44 outcomes) is the agent's doing.** I re-graded one state from each of the 8 tasks involved and read the test logs. In every case the new tests reference code the agent had not written yet (for example `undefined: config.MetricsConfig`, `cannot import name 'SolrUpdateState'`). Go then fails to build the test package, or Python fails to import the test file, so no test runs. The other 286 failures are ordinary: the tests ran and some failed.
3. **Environment limits the agent works under.** These make tasks harder, but none of them is a grading error:
   - **New Go dependencies can't be fetched.** In 4 Go tasks the reference fix adds modules that are not in the image's module cache: flipt-2ca5dfb3, flipt-c1728053, teleport-7744f72c and navidrome-874b17b8. The agent has no network, so it can't download them, build them or test them. Grading has network, so a correct `go.mod` written without testing still passes, and Haiku did solve 3 of these 4 at least once. In teleport-7744f72c an import added without the exact version in `go.mod` resolves to the latest netlink, which needs a newer Go than the image has.
   - **Cold builds and test runs are slower than the 120-second command limit.** 56 of 6,412 agent commands (0.9%) timed out, mostly in element-web (jest), vuls (`go build/vet/test`) and webclients. Timed in an agent container (with other containers running, so inflated):

     | Command | Cold cache | Warm cache |
     |---|---:|---:|
     | vuls `go build ./... && go vet && go test ./scanner/` | about 24 min | 16 s |
     | element `npx jest test/utils` | about 27 min | 30 s |

     Partial results are cached between commands in the same container, so repeated attempts get further. A fresh branch container starts cold again. Grading containers use a shared warm Go cache; agent containers deliberately don't, because that cache holds compiled held-out tests.
   - **The output limit ends runs early.** 61 of 614 rollout rows (10%) ended in `RepeatedFormatError`: three replies in a row cut off at 4,096 output tokens, usually while writing a whole file in one command. This is concentrated in teleport-1316e672, ansible-40ade1f8, flipt-2ca5dfb3, ansible-d33bedc4 and teleport-7744f72c. Four tasks ended their *base* run this way. The rerun with 16,384 tokens (`runs/swepro-hard-out16k/`) measures how much this matters (see below).

   Possible fixes, if the team wants them (each one changes the setup, so it needs a fresh collection):
   - pre-download the reference fix's new modules into the image (the agent could then see that they exist);
   - warm an agent-safe build cache built from the original repo only, without the held-out tests;
   - raise the command limit or the output limit.

4. **Visible tests are a weak and often misleading signal on these tasks.**
   - 6 of the 24 tasks have no visible tests: every selected test is new in Scale's test patch.
   - In 11 of the 18 tasks that do have visible tests, the *correct* fix makes visible tests fail while the untouched repo passes them. The fix changes code that the old tests rely on. Only 7 tasks have visible tests that also pass with the reference fix.
   - In the run data, among the tasks that have both visible passes and visible fails, the held-out pass rate is lower after a visible pass than after a visible fail (`REPORT.md`, visible table).
   - So the POMDP's main observation (submitted, visible pass) carries little information here, and partly points the wrong way.

## Results

**How often Haiku solves these tasks:** the base run's state at its last decision point passes held-out on 11 of 24 tasks. Some branch solves it on 18 of 24. Six tasks are never solved: ansible-40ade1f8, element-66d0b318 and four openlibrary tasks.

**Success by action** (held-out pass rate, mean over decision points, `REPORT.md`):

| Decision point | continue | reset_context | rollback | restart | restart_full | stop |
|---|---:|---:|---:|---:|---:|---:|
| step 10 | 0.52 | 0.50 | (= restart) | 0.29 | 0.45 | 0.36 |
| step 20 | 0.73 | 0.64 | 0.61 | 0.15 | 0.15 | 0.55 |
| early (submit or exit) | 0.53 | 0.47 | 0.53 | 0.36 | 0.42 | 0.42 |

What the table shows:
- Continue is best everywhere.
- The 10-step restart is worst.
- restart_full is close to continue at step 10 but no better.

**POMDP vs. baselines** (leave-one-task-out, λ = 0):

| Policy | Success |
|---|---:|
| oracle (hindsight) | 0.681 |
| pomdp-exact | 0.597 |
| pomdp-qmdp | 0.597 |
| always-continue | 0.597 |
| stop-on-submit-and-visible-pass | 0.597 |
| fixed-stop | 0.333 |

- The POMDP picks continue almost everywhere and matches always-continue. It never beats the best simple rule (paired interval [+0.000, +0.000]).
- The oracle shows about 8 points of headroom, but the observations can't tell which points those are. That fits finding 4.
- This is the same conclusion as the Nov 25 dev result.

**Does rollback help?** (`rollback_check.json`, `policies/rollback_check.py`) The check covers the 47 decision points where rollback differs from restart: stage2-issues, heldout-issues and swepro-hard.
- Rollback never beats the best other action at any of them.
- It ties at 41: at 22 every action succeeds, at 17 every action fails, and at 2 the outcome is mixed.
- It loses at 6.

So at this granularity (back one 10-step checkpoint), rollback adds nothing. See the rollback limitation in `docs/HANDOFF_NOV25.md`.

## Output-limit rerun (16,384 tokens)

The rerun covers the 4 tasks whose base run ended on the output limit (`runs/swepro-hard-out16k/`, `--max-output-tokens 16384`), with everything else the same. It used 876 calls and cost $1.14.

| Task | Base run, 4k → 16k | Base solved | Outcomes solved | Format-error rows |
|---|---|---|---:|---:|
| ansible-40ade1f8 | exit at 6 → submit at 9 | no → no | 0.00 → 0.19 | 11 → 1 |
| teleport-7744f72c | exit at 8 → submit at 17 | no → **yes** | 0.38 → 0.91 | 4 → 1 |
| teleport-1316e672 | exit at 13 → submit at 13 | no → **yes** | 0.06 → 0.97 | 25 → 0 |
| flipt-2ca5dfb3 | exit at 14 → runs to 20 | no → **yes** | 0.16 → 0.41 | 8 → 0 |

On these tasks the 4,096-token limit, not the agent's ability, was the main cause of failure. With 16,384 tokens:
- format-error exits almost disappear (48 rows → 2);
- 3 of the 4 base runs solve the task.

This is one base trajectory per task, so the per-task numbers are noisy. The direction is clear, though.

**Implication:** the 4k limit is a confound in the main batch. It turns some solvable tasks into "stuck" ones through truncation, not reasoning. The options are:
- keep the main batch as it is and report the limit as part of the base agent's setup, with this rerun as a sensitivity check;
- or recollect all 24 tasks at 16k for clean data. That's about 5,500 calls, roughly $6 and about 5 hours at 4 tasks at a time.

This is a team decision.

## Recollection at 32,768 output tokens and 6 CPUs (Nov 29)

We recollected all 24 tasks with the two environment limits fixed (`runs/swepro-hard2/`; numbers in `results/swepro2/`). The changes:
- 32,768 output tokens instead of 4,096;
- 6 CPUs per container instead of 2, running 2 tasks at a time instead of 4.

Everything else is the same. It used 5,590 calls, cost $6.30 and took about 15 hours of task time. Nothing errored.

**The checks are clean:**
- no agent command hit the 120 s limit (the old batch had 118 such timeouts in its trajectory files);
- no trajectory ended in `RepeatedFormatError` (the old batch had 61 rows);
- only 3 of the 5,590 calls reached 32k output tokens;
- no grading run timed out, no process ran out of memory, no output contains the API key, and no containers were left over.

The Go dependency gap (finding 3) is unchanged, because it matches Scale's original images.

**How much easier the tasks got.** Mean held-out pass rate over all outcomes per task, with tasks that changed by more than 0.15:

| Task | Old batch | New batch |
|---|---:|---:|
| teleport-1316e672 | 0.06 | 0.91 |
| ansible-40ade1f8 | 0.00 | 0.81 |
| navidrome-69e0a266 | 0.09 | 0.66 |
| teleport-7744f72c | 0.38 | 0.91 |
| element-66d0b318 | 0.00 | 0.53 |
| openlibrary-322d7a46 | 0.00 | 0.53 |
| vuls-5af1a227 | 0.50 | 0.81 |
| ansible-d33bedc4 | 0.62 | 0.84 |

navidrome-69e0 and vuls-5af1 had no cut-off replies before, so part of the gain comes from the faster builds. Three openlibrary tasks (53d376b1, 6e889f4a, b67138b3) are still close to 0.

**Success by action** (`results/swepro2/REPORT.md`):

| Decision point | continue | reset_context | rollback | restart | restart_full | stop |
|---|---:|---:|---:|---:|---:|---:|
| step 10 | 0.81 | 0.64 | (= restart) | 0.41 | 0.72 | 0.52 |
| step 20 | 0.89 | 0.74 | 0.59 | 0.07 | 0.07 | 0.56 |
| early (submit or exit) | 0.93 | 0.93 | 0.92 | 0.64 | 0.69 | 0.93 |

**POMDP vs. baselines** (leave-one-task-out, λ = 0):

| Policy | Success |
|---|---:|
| oracle (hindsight) | 0.931 |
| pomdp-exact | 0.917 |
| pomdp-qmdp | 0.917 |
| always-continue | 0.917 |
| reset-at-last | 0.861 |
| fixed-stop | 0.542 |

**What this means:**
- With the limits fixed, Haiku solves 22 of 24 tasks just by continuing.
- The oracle is only 1.4 points above always-continue, so no recovery policy can gain much on these tasks.
- Most of the old batch's 8-point headroom came from the environment limits, not from situations where recovery helps.
- The POMDP again picks continue (λ ≤ 3). At λ = 10 it stops or resets early in some episodes, ties the best baseline on reward, and loses no success.
- Visible tests are still a weak signal. Within the 7 mixed tasks, held-out pass is 72% after a visible pass and 60% after a visible fail.

**Rollback** (`results/swepro2/rollback_check.json`, over stage2-issues, heldout-issues and swepro-hard2): over 48 decision points, rollback never beats the best other action. It ties at 43 (28 all succeed, 14 all fail, 1 mixed) and loses at 5.

**For the report:** recovery decisions only matter where the base agent can get stuck. On SWE-bench Pro hard tasks with a well-provisioned Haiku, it rarely gets stuck, so always-continue is close to optimal. The old batch is still useful as a constrained setting: with 4k output and 2 CPUs the agent gets stuck more often, but the POMDP still couldn't find the 8 points of headroom from (submitted, visible) observations. Both batches suggest the observation, not the action set, is the bottleneck.
