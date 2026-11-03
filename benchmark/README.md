# Benchmark: RefactorBench subset (issues #4, #5)

Code in this directory was written with AI assistance (Claude); disclose it in the status update and the final report.

## Reproduce

```sh
python3 benchmark/fetch.py                           # ~5 s: fetch pinned data, verify hashes, build snapshot repos
python3 benchmark/split.py                           # print the committed split and check it against the rule
python3 benchmark/setup_env.py --python python3.12   # ~2 min: venvs + existing test suites -> setup_report.json
~/.cache/cs238/venvs/harness/bin/python benchmark/validate.py   # ~5 min: references, mutants, alternatives -> validation.json
```

Requires git and Python ≥ 3.11 to run the scripts. Use Python 3.12 for the venvs (`uv python install 3.12` if you don't have it); the lock files target it. Large files go in `$CS238_CACHE` (default `~/.cache/cs238`), not in this repo.

## Files

| File | What it is |
|---|---|
| `tasks.toml` | The 16 tasks, their checkers, the pinned RefactorBench commit, git tree hashes, and the snapshot commit SHAs |
| `fetch.py` | Blobless sparse fetch of the pinned commit; hash checks; one git repo per snapshot |
| `split.py`, `split.json` | Pre-declared dev/held-out split (committed before any model run) |
| `env/*.in`, `env/*.lock.txt` | Test dependencies per repo, locked to PyPI as of 2024-07-01 |
| `testenv.py` | The allowlisted environment variables used for every test run |
| `setup_env.py`, `setup_report.json` | Venv build and existing-suite baseline for one machine |
| `tests.toml` | Per task: visible test groups, fixed checker (if any), mutants, alternative correct solutions |
| `references/*.patch` | Our reference solution for each task (following the base text) |
| `behavioral/` | Held-out behavioral tests, one file per task, plus `cs238_common.py` |
| `checkers_fixed/` | Minimal documented checker fixes (audit decisions A–C); the originals stay untouched |
| `CHECKER_AUDIT.md` | Every checker audited against its task text and reference; decisions and fixes |
| `mutants/` | Mutants that need a patch file (the rest are declared in `tests.toml`) |
| `prompts_lazy_names.toml` | Lazy-plus-required-names prompt drafts for the #8 comparison |
| `validate.py`, `validation.json` | Checks references pass, mutants fail, and alternatives pass the fixed checkers |

## Design choices

- **Pinned data, verified by content.** `tasks.toml` records git tree hashes for every path we use. The snapshot commits use a fixed author and date, so their SHAs are the same on every machine, and `fetch.py` checks them.
- **The package is not installed into the venv.** Each harness branch gets its own git worktree, and tests run with `PYTHONPATH=<worktree>/src`. One venv per repo then serves every branch, and an editable install can't silently point at the wrong copy.
- **Dependencies are locked to the snapshot's era.** Both snapshots date from about June 2024 (just after requests 2.32.3, and Flask 3.1.0.dev with PR #5496). Flask's suite turns warnings into errors, so later releases of its dependencies could break baseline tests. The Flask lock matches Flask's own pinned `requirements/tests.txt`.
- **Tests run in an allowlisted environment** (`testenv.py`): `PATH`, locale and a throwaway `HOME`, with nothing inherited. Without this, the cloud workspace's `HTTPS_PROXY`/`NO_PROXY` made 17 extra requests tests fail, and those are the proxy tests covering `resolve_proxies` and `select_proxy`, which two of our tasks edit. A real `~/.netrc` or leaked tokens would cause similar problems.

## Baseline (unmodified snapshots, cloud workspace, Python 3.12.13)

| Repo | Venv install | Suite | Result | Worktree (per-branch setup) |
|---|---:|---:|---|---:|
| requests | 7 s | 80 s | 585 passed, 5 failed, 16 skipped | 0.06 s |
| flask | 5 s | 4 s | 483 passed, 1 failed, 2 skipped | 0.07 s |

Setup is per repo, not per task: all tasks in a repo share the snapshot and the venv, so a task's incremental setup is one worktree plus a test run. Most of requests' 80 s comes from a few slow timeout and test-server tests, so #5 can choose a fast visible subset.

Tests that fail before any edit, and why:

| Test | Cause | Machine-dependent? |
|---|---|---|
| requests `TestPreparingURLs::test_different_connection_pool_for_mtls_settings` | The snapshot's mTLS client certificate expired on 2026-03-13 | No: fails everywhere now |
| requests `TestTimeout::test_connect_timeout[*]`, `test_total_timeout_connect[*]` (4) | Need a direct route to 10.255.255.1 so the connect can time out; the cloud sandbox has none | Yes: rerun on the collection machine |
| flask `test_cli::test_get_version` | Reads `importlib.metadata.version('flask')`; we deliberately don't install Flask | No: comes from the design |

None of these touch the code any task edits. #5 should leave them out of both the visible and held-out sets.

## Tests per task (#5)

**Visible** tests are what the agent may run in its workspace. **Held-out** tests are never shown to the agent; they're graded on a separate copy (`harness/grade.py: heldout`). Held-out results are recorded in three parts:
1. **The RefactorBench checker, original and fixed.** The fixed copy exists only where an audit decision applies, and pass/fail is recorded under both.
2. **`behavioral/test_<task>.py`.** It always starts by importing the package in a fresh interpreter, one process per touched module, then exercises the refactored behavior. For the add-log tasks it also spies on the callers to check they pass `log=True`.
3. **The visible groups re-run with the reference solution's test files** copied over the agent's, so editing the tests can't make them pass.

Visible sets are the task-relevant files, with `test_requests.py` narrowed by `-k` (the full file takes ~40 s). Runtimes below are for the reference state on the cloud workspace, measured during `validate.py` with 4 tasks graded in parallel. They include the sandbox and export overhead, and the held-out time also covers checkers and behavioral tests.

| Task | Visible pytest groups | Visible tests | Visible (s) | Held-out (s) | Mutants |
|---|---|---:|---:|---:|---:|
| `add-log-parameter-get-encoding-from-headers` | tests/test_utils.py; tests/test_requests.py -k encoding | 206 | 5.9 | 9.4 | 2 |
| `add-log-parameter-resolve-proxies` | tests/test_utils.py; tests/test_requests.py -k proxy or Proxy | 220 | 6.2 | 8.0 | 2 |
| `add-log-parameter-select-proxy` | tests/test_utils.py; tests/test_requests.py -k proxy or Proxy | 220 | 6.1 | 9.0 | 2 |
| `combine-from-key-to-key` | tests/test_utils.py; tests/test_requests.py -k not TestTimeout and not test_encoded_methods | 517 | 15.6 | 17.7 | 2 |
| `combine-internal-utils-utils` | tests/test_utils.py; tests/test_requests.py -k not TestTimeout and not test_encoded_methods | 517 | 13.3 | 17.9 | 3 |
| `move-hooks-sessions` | tests/test_hooks.py; tests/test_requests.py -k not TestTimeout and not test_encoded_methods | 317 | 13.3 | 16.3 | 2 |
| `new-cookie-utils-class` | tests/test_utils.py; tests/test_requests.py -k not TestTimeout and not test_encoded_methods | 517 | 12.4 | 14.3 | 2 |
| `rename-lookup-dict-dict-lookup` | tests/test_structures.py; tests/test_requests.py -k status or codes | 24 | 3.0 | 9.5 | 2 |
| `rename-super-len-complex-len` | tests/test_utils.py; tests/test_requests.py -k len or Len or length | 222 | 6.4 | 10.0 | 2 |
| `split-warnings-exceptions` | tests/test_utils.py; tests/test_requests.py -k warn or Warn | 203 | 6.1 | 10.8 | 2 |
| `add-log-parameter-get-debug-flag` | tests/test_helpers.py; tests/test_cli.py; tests/test_basic.py | 218 | 5.8 | 8.7 | 2 |
| `add-log-parameter-get-flashed-messages` | tests/test_basic.py; tests/test_templating.py | 159 | 4.1 | 5.5 | 2 |
| `debughelpers-to-helpers.py` | tests/test_basic.py; tests/test_templating.py; tests/test_helpers.py | 193 | 4.7 | 7.5 | 2 |
| `rename-send-from-directory` | tests/test_helpers.py; tests/test_blueprints.py; tests/test_basic.py | 221 | 5.3 | 7.2 | 2 |
| `render-template-str` | tests/test_templating.py; tests/test_appctx.py; tests/test_blueprints.py; tests/test_json.py | 137 | 5.6 | 6.8 | 2 |
| `stream-template-str` | tests/test_templating.py | 32 | 1.6 | 3.4 | 2 |

## Validation summary (`validation.json`, 2026-11-03, code 40ff3a3)

- **References:** 16/16 pass the visible tests, the behavioral tests and the fixed checker. 15/16 pass the original checker; the exception is get-encoding (audit decision A).
- **Mutants:** 33/33 are rejected by the behavioral tests. **9 pass the original checker** and 9 pass the fixed one; with a checker as the only held-out test, these would count as successes. **9 pass the visible tests.** They're mostly add-log mutants, because the repos' own tests never check the call sites. These are the "visible pass, held-out fail" states the false-acceptance metric is for.
- **Alternatives:** 3/3 alternative correct solutions are accepted by the fixed checkers; all 3 are rejected by the original ones (the evidence for fixes B and C).
- **Original snapshots:** every one fails its behavioral tests and both checkers.
- **Problems:** none.
