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

## Modules

| File | Role |
|---|---|
| `sandbox.py` | bubblewrap environment: real shell, `/workspace` the only writable mount, no network, allowlisted env |
| `store.py` | bare git repo outside the sandbox holding every checkpoint's files; restore and export |
| `actions.py` | `Checkpoint`, and the starting state for continue / reset_context / rollback / restart (stop = grade only) |
| `agent.py` | `BranchAgent`: mini-SWE-agent's `DefaultAgent`, resumable from any history, step cap enforced by us |
| `models.py` | `WorkerModel` (litellm, key from env only) and `ScriptedModel` (fake, same message shapes) |
| `ledger.py` | one JSON line per call (uncached / cache-write / cache-read / output tokens, cost), prospective caps |
| `grade.py` | visible tests and the RefactorBench checker, each on a fresh export of a commit |
| `run.py` | one task: base trajectory → checkpoints → all branches → graded outcomes |
| `config/pilot.toml` | worker, schedule, caps, prices, prompt notes |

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

## Open questions for the team

1. **Early submission.** If the agent submits before step 10, the runner checkpoints at that point (`submitted: true`), and that trajectory has no later decision points. Alternatives: keep the base going with the neutral nudge until step 20, or treat early submission as `stop` only.
2. **Rollback at step 10 equals restart.** The previous checkpoint is step 0, which has the original files and the initial prompt. The runner reuses restart's samples (`reused_from`) instead of paying twice, which saves 30 calls per task. An alternative is a mid-point rollback target, but that's a different action definition.
3. **The neutral continue message** after a submission (`continue_after_submit` in the config).
4. **Possible saving.** The base trajectory's steps 11–20 are themselves a sample of "continue from step 10". Counting them as repeat 0 would save 10 calls per task.
5. **Visible tests (#5).** The default is the whole `tests/` directory: requests takes ~80 s per grade, and a task grades ~26 states.
6. **Token accounting.** On the first real call, check litellm's usage fields against Anthropic's raw usage (see `ledger.usage_from_response`).
