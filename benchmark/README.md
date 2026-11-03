# Benchmark: RefactorBench subset (issues #4, #5)

Code in this directory was written with AI assistance (Claude); disclose it in the status update and the final report.

## Reproduce

```sh
python3 benchmark/fetch.py                           # ~5 s: fetch pinned data, verify hashes, build snapshot repos
python3 benchmark/split.py                           # print the committed split and check it against the rule
python3 benchmark/setup_env.py --python python3.12   # ~2 min: venvs + existing test suites -> setup_report.json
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
