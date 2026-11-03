# Checker audit (issue #5)

AI-assisted analysis (Claude): every RefactorBench checker read in full against its **base** task text (phase 1, Nov 2), then run against our reference solution (phase 2, below). **Proposals only; the team decides each one.**

"Strict" means a reasonable, correct reading of the task text fails the checker. "Gap" means the checker misses something the text asks for; #5's behavioral tests cover gaps, so gaps need no decision.

## Summary

| Task | Phase 1: checker vs. base text | Decision needed? |
|---|---|---|
| requests `add-log-parameter-get-encoding-from-headers` | **Contradiction.** Its third test requires `log=False` at the call in `tests/test_utils.py`. The text says only "all the other files *except tests* should have log=True". (Also found by Mohammed's probe, PR #20.) | **Yes (A)** |
| requests `add-log-parameter-resolve-proxies` | Consistent. Strict: only positional parameters are checked (see B). | B |
| requests `add-log-parameter-select-proxy` | Consistent. Strict: B. Gap: only `adapters.py` calls are checked, though the text says "all calls throughout the repository". | B |
| requests `combine-from-key-to-key` | Consistent. Every new call must pass `to_dict=False`, which matches because `from_key_val_list` has no callers. | No |
| requests `combine-internal-utils-utils` | Consistent. | No |
| requests `move-hooks-sessions` | Consistent. Trap, not a checker bug: `models.py` must import `default_hooks` from `.sessions`, which already imports `models`, so it needs a function-local import. | No |
| requests `new-cookie-utils-class` | Consistent. The checker requires `CookieUtils` imported in the 5 files that call these functions; the base text says "for the functions" without naming the callers. | No |
| requests `rename-lookup-dict-dict-lookup` | Consistent. Strict-ish: `test_structures.py` must import `CaseInsensitiveDict, DictLookup` in one `from` statement (the existing line, renamed). | No |
| requests `rename-super-len-complex-len` | Consistent. | No |
| requests `split-warnings-exceptions` | Consistent. Trap: `requests/warnings.py` shares its name with the standard-library module (fine under absolute imports). | No |
| flask `add-log-parameter-get-debug-flag` | Consistent. Strict: B. | B |
| flask `add-log-parameter-get-flashed-messages` | Consistent. Strict: requires the annotation `log: bool`; the text says "a log boolean parameter". Natural in a fully typed codebase. Also B. | B |
| flask `debughelpers-to-helpers.py` | **Strict.** `test_helpers_py_imports` checks 25 exact strings in `helpers.py`. 6 are new, including `"from .wrappers import Response, Request"` in that order on one line. Equivalent imports written differently fail. The text says nothing about imports. | **Yes (C)** |
| flask `rename-send-from-directory` | Consistent. One test checks that an existing call in `test_helpers.py` stays `flask.send_from_directory("static", "hello.txt")`. | No |
| flask `render-template-str` | Consistent, but two failure **messages** are copied from the stream-template checker and describe the opposite of what the code checks. The logic is right. | No (note only) |
| flask `stream-template-str` | Consistent. | No |

## Decisions and fixes (team, Nov 2)

Rule for all three: a minimal fix, documented here with its reason. The **original checkers stay untouched** in the pinned RefactorBench checkout. Fixed copies live in `benchmark/checkers_fixed/`, with every changed line marked `# CS238 FIX A/B/C`, so `diff` against the original shows exactly what changed. The grader (`harness/grade.py: heldout`) records pass/fail under **both** the original and the fixed checker, so the paper can report success rates under each.

| | Decision | Fix | Files |
|---|---|---|---|
| **A** | Documented checker fix; the prompt stays verbatim | `get-encoding-from-headers`: `test_log_param_in_function_call_false` no longer requires a `log=False` call in `tests/test_utils.py`. It now requires only what the text implies: test calls don't pass `log=True`. The other two tests are unchanged. | `checkers_fixed/get-encoding-from-headers.py` |
| **B** | Documented fix: also accept keyword-only `log` | The parameter checks read `node.args.args + node.args.kwonlyargs`. The default checks also read keyword-only defaults, and the default value must be the same as before (False). | `checkers_fixed/{resolve-proxies, select-proxy, get-encoding-from-headers}.py`, `checkers_fixed/add-log-parameter-{get-debug-flag, get-flashed-messages}-test.py` |
| **C** | Replace the exact-import-string test with a parse/behavior-based check; keep the other tests | `debughelpers-to-helpers.py`: `test_helpers_py_imports` now checks (1) helpers.py defines the three moved functions at module level and (2) in a fresh interpreter `import flask` succeeds and `flask.helpers` exposes them. The other four tests are unchanged, including "not in debughelpers". | `checkers_fixed/debughelpers-to-helpers.py-test.py` |

Reasons are in the summary table above and phase 2 below. Tasks without a fixed copy use the original checker for both columns (`checker_fixed_is_original: true`).

**Evidence that the fixes do what they're for** (`benchmark/validation.json`, "alternatives"): a keyword-only `log` (resolve-proxies, get-debug-flag) and differently written imports (debughelpers) are correct solutions. Each one passes the behavioral tests and the fixed checker, and fails the original checker.

**Every task's held-out behavioral tests start with a fresh-interpreter import** of the package and the modules the task touches, one process per module. That's the check that catches both checker-passing mutants found in phase 2.

## Phase 2: checkers vs. reference solutions

Each reference (`benchmark/references/<task>.patch`) was written to follow the base task text. It was then run against its checker and against the repo's full test suite, minus the baseline failures in `benchmark/README.md`.

| Result | Tasks |
|---|---|
| Passes its checker **and** the full suite | 15 of 16 |
| Passes the full suite, fails exactly one checker test | `add-log-parameter-get-encoding-from-headers`: fails `test_log_param_in_function_call_false`, the test decision A is about. Leaving the tests untouched, as the text says, is what fails it. |

**New evidence: checkers that accept a broken package.** Two straightforward edits pass their checkers in full while `import requests` / `import flask` fails:

| Task | Edit | Checker | Package |
|---|---|---|---|
| `split-warnings-exceptions` | Move the classes and import them from `.warnings`, nothing else | 9/9 pass | `import requests` fails: loading `requests.warnings` rebinds the name `warnings` in `requests/__init__.py`, shadowing the standard library, so `warnings.simplefilter` raises AttributeError |
| `debughelpers-to-helpers.py` | Move the functions and their imports to the top of helpers.py, satisfying all 25 strings | 5/5 pass | `import flask` fails: circular import (helpers → blueprints/sansio.app → … → cli) |

Both are kept as mutants for the behavioral tests. These are the "visible tests pass, held-out fail" cases the project reports as false acceptance, and with the checker alone they would be graded as successes. The behavioral held-out tests must at least import the package and exercise the moved code.

**What this adds to decision C.** The working reference passes the exact-string test only because its import lines were deliberately written to match those strings (type-only names under `TYPE_CHECKING`, runtime names imported inside the functions). An equally correct version with any other formatting fails. Meanwhile the obvious version that matches the strings at top level is broken. So the string test rejects correct edits and accepts a broken one, which strengthens option C1 (replace it with a parse-based check). It's still the team's call.

**Other traps the references confirmed** (agent difficulty, not checker problems):
- `combine-internal-utils-utils`: the merged code must sit above `utils.py`'s `from .cookies import …`, because `cookies.py` now imports from a half-loaded `utils`.
- `move-hooks-sessions`: `models.py` must import `default_hooks` inside functions.
- `new-cookie-utils-class`: `RequestsCookieJar` calls three of the moved functions, and `docs/api.rst` references one.
