# Harness: recovery branches on real tasks (issue #6)

Code in this directory was written with AI assistance (Claude) and reviewed by the team; disclose it in the report. It builds on mini-SWE-agent 2.4.6: its `DefaultAgent`, message formats and prompt templates (`mini.yaml`) are used as published. Our code adds the sandbox, checkpoints, actions, ledger and grading.

## Setup and tests

```sh
python3 benchmark/fetch.py && python3 benchmark/setup_env.py --python python3.12   # see benchmark/README.md
apt-get install bubblewrap                                                        # Linux only
uv venv -p 3.12 ~/.cache/cs238/venvs/harness
VIRTUAL_ENV=~/.cache/cs238/venvs/harness uv pip install mini-swe-agent==2.4.6 pytest==8.3.5
~/.cache/cs238/venvs/harness/bin/python -m pytest harness/tests -q      # ~30 s, fake model only
```

Try a run with the fake model (no API calls):

```sh
~/.cache/cs238/venvs/harness/bin/python -m harness.run --task render-template-str --fake-script noop --repeats 1 --visible tests/test_templating.py
~/.cache/cs238/venvs/harness/bin/python -m harness.run --task render-template-str --plan     # call budget only
```

Real model calls are refused unless all of these hold: the API key is in the environment, `[budget]` caps are non-zero, the model has a `[prices]` entry, and `--approved-plan` is passed.

## Real-task pilot (#8)

`python -m harness.pilot stage0|stage1|stage2` runs the approved plan in `DRY_RUN_PLAN.md` one gated stage at a time. Each stage writes `runs/<stage>/REPORT.md` and stops. Every run's data and `spend/ledger.jsonl` are committed and pushed after the run. `python3 harness/estimate.py` reproduces the cost estimates. `--fake` runs any stage with the scripted model.

## SWE-bench Pro on Docker (Nov 26)

The 29 hard SWE-bench Pro tasks (`benchmark/swepro/`) run on a second backend: each branch is a container from the task's native arm64 image instead of a bubblewrap sandbox over a host checkout. Everything above the workspace is shared: `BranchAgent`, the actions, the schedule, the ledger and caps, and the outcome rows.

```sh
python3 -m venv ~/.cache/cs238/venvs/harness && ~/.cache/cs238/venvs/harness/bin/pip install mini-swe-agent==2.4.6 pytest==8.3.5
~/.cache/cs238/venvs/harness/bin/python -m pytest harness/tests/test_docker.py -q     # ~2 min, fake model, needs Docker + one image
~/.cache/cs238/venvs/harness/bin/python -m harness.swepro list
~/.cache/cs238/venvs/harness/bin/python -m harness.swepro run --task openlibrary-53d376b1 --fake-script gold --checkpoints 2 4 --branch-steps 2 --step-cap 6 --repeats 1
~/.cache/cs238/venvs/harness/bin/python -m harness.swepro batch --stage NAME --split dev --jobs 4 [--approved-plan]
```

| | bubblewrap backend | Docker backend |
|---|---|---|
| Workspace | host dir mounted at `/workspace` | container at `/app`, `--network none`, one per branch |
| Commands | new process per command | `docker exec` per command (no shell state; files in `/tmp` and background processes last until the branch ends) |
| Checkpoint | every file but `.git`, in a bare git store | overlay of `/app` against the image, as a tarball on the host (`docker_env.py` docstring lists what is kept) |
| Visible tests | task's pytest groups | Scale's `run_script.sh` + `parser.py` on the agent's files, for the selected tests that exist in the original repo (none for 8 of the 29 tasks: all their tests are new in the upstream test patch) |
| Held-out | checker + behavioral tests | Scale's `tests/test.sh` unchanged in a fresh container (resets test files, applies the test patch, all FAIL_TO_PASS + PASS_TO_PASS must pass); the same script that validated each task |

- The host environment never reaches a container: `docker exec` gets only the `-e` flags in `docker_env.EXEC_ENV`. `test_docker.py` checks this with a sentinel key, and checks there is no network.
- Grading containers for Go tasks share a per-image build cache volume (`cs238-gocache-<task>`). Agent containers never mount it, because it holds compiled held-out tests.
- `batch` runs tasks in threads. Paid calls from all threads go through one `SharedSpendLog`, which reserves each call's worst case until it is recorded, so the cumulative caps hold exactly as with one runner.
- Every container carries the label `cs238.harness=1` and `cs238.run=<run id>`; runs remove their own containers when they end.

## Modules

| File | Role |
|---|---|
| `sandbox.py` | bubblewrap environment: real shell, `/workspace` the only writable mount, no network, allowlisted env |
| `store.py` | bare git repo outside the sandbox holding every checkpoint's files; restore and export |
| `actions.py` | `Checkpoint`, and the starting state for continue / reset_context / rollback / restart (stop = grade only) |
| `agent.py` | `BranchAgent`: mini-SWE-agent's `DefaultAgent`, resumable from any history, step cap enforced by us |
| `models.py` | `WorkerModel` (litellm, key from env only) and `ScriptedModel` (fake, same message shapes) |
| `ledger.py` | one JSON line per call (uncached / cache-write / cache-read / output tokens, cost); per-run and cumulative caps |
| `grade.py` | visible test groups, and held-out grading (original checker, fixed checker, behavioral tests, recorded separately), each on a fresh export of a commit |
| `run.py` | one task: base trajectory → checkpoints → all branches → graded outcomes |
| `docker_env.py`, `swepro.py` | Docker backend and SWE-bench Pro tasks/grading/batch driver (section above) |
| `config/pilot.toml` | worker, schedule, caps, prices, prompt notes |
| `pilot.py`, `pilot_report.py` | #8 stage driver (gates, persistence, commits) and per-stage report |
| `estimate.py`, `DRY_RUN_PLAN.md` | token/cost estimator and the approved #8 plan |

## Design choices

- **Isolation by sandbox, not by command rules.** The agent has a normal bash shell, so `rm`, `sed` and `git diff` behave as usual (the probe's CLI permission layer blocked a legitimate `rm`). bubblewrap provides the boundary: no network, nothing visible outside `/workspace`, the venv and system directories, and a clean environment. mini-SWE-agent's `LocalEnvironment` would pass the parent's whole environment, API key included, to every command, so we don't use it.
- **One path for every branch.** Each branch's directory is mounted at `/workspace`, so paths in a saved history stay valid when that history resumes in another branch.
- **Restore semantics** (also written into each run's `manifest.json`):
  - Files: everything except `.git`, ignored files included.
  - History: the exact message list.
  - Inner `.git`: recreated at the original commit.
  - Shell state: none, since every command is a new process.
- **Held-out tests stay out of view.** The checker is copied only into a temporary export used for grading, never into a workspace. Grading also has no side effects on branches.
- **Step cap and budget are ours.** One step = one model call. Malformed replies count, because they're billed. Before every call the ledger checks the worst case (whole prompt at the dearer input rate plus a full-length reply) against the caps, so caps are never crossed.
- **Published prompts.** The prompt is mini-SWE-agent's `mini.yaml` text verbatim, plus a short environment note: paths, how to run tests, no network, don't commit or stash. Reset context adds the current diff and the latest visible test output, with no summary of the failed attempt (README default).

## Decisions (team, Nov 2)

1. **Early submission.** If the agent submits before a scheduled step, the runner checkpoints there (label `early-submit@<step>`, `decision_kind: "early_submit"`), and that trajectory has no later decision points. Every outcome row carries `decision_kind` (`fixed`, `early_submit` or `early_exit`) and `decision_step`, so early decision points are analyzed separately from the fixed step-10/20 ones.
2. **Rollback at step 10 equals restart.** At the first decision point the previous checkpoint is step 0, so rollback's starting state is identical to restart's. The runner reuses restart's samples (`reused_from: "restart repeat r"`). **So step 10 has 3 distinct rollout actions (continue, reset context, restart), and step 20 has 4.**
3. **The neutral continue-after-submit message** stays as written in `config/pilot.toml`.
4. **The base trajectory's steps 11–20 are continue repeat 0 at step 10.** They start from exactly continue's state (same files, history and model, with the format-error count reset per segment), so the outcome row is `repeat: 0, reused_from: "base steps 11-20"`, and repeats 1 and up are run fresh. This also applies when the base submits inside the window.
5. **Visible tests:** a task-relevant subset per task, defined in #5 with its runtime recorded.

With 3 repeats this gives at most **220 calls per task**: 20 base + (8 + 12) branches × 10. Run `python -m harness.run --task X --plan`.

## Spend control

Two layers of caps, both checked before every paid call against that call's worst case:

| Layer | File | Config |
|---|---|---|
| Per invocation | `<run>/ledger.jsonl` | `max_calls`, `max_cost_usd` |
| Across all invocations | `spend/ledger.jsonl` (**in the repo, commit it with run data**) | `max_total_calls`, `max_total_cost_usd` |

- The cumulative log is in the repo, not the cache, because this cloud workspace can be reclaimed after inactivity.
- A paid runner holds `spend/ledger.jsonl.lock` exclusively, so two runners can't both pass a check against the same remaining budget.
- Fake-model runs never touch the cumulative log.
- The worst-case estimate assumes at least 2.5 characters per token. After each call it compares characters sent with tokens billed, and if real content is denser it uses the worst ratio seen (+10%). One unusually dense first call could still overshoot by part of one call.
- The API key's Console spend limit is the backstop, not the plan.

## Still to verify on the first real call

On the dry run's first call, check litellm's usage fields against Anthropic's raw usage (see `ledger.usage_from_response`).
