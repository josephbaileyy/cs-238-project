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

## Decisions

**A. get-encoding-from-headers: the checker contradicts the task text.**
1. Documented checker fix: drop `test_log_param_in_function_call_false`, or relax it to "test calls are unchanged or pass log=False". Keep the other two tests. Record the patched checker's hash next to the original's.
2. Change our prompt instead: append "and pass log=False in the tests" to the base text (and the lazy-plus-names text). The checker stays upstream's, but the prompt departs from the published wording.
3. Drop the task: 15 tasks remain (9 requests, 6 flask). It's in the dev split, so dev would have 9 tasks.

*Analysis:* option 1 keeps the published prompt and changes only an assertion the text doesn't support. Option 3 is the cleanest but loses a task.

**B. Five add-log checkers only look at positional parameters** (`node.args.args`). A keyword-only `def f(..., *, log=False)` is a correct reading of every one of these task texts, and it fails.
1. Leave as is and document it: the base texts don't suggest keyword-only, and Mohammed's probe saw agents add positional `log=False`.
2. Documented fix: also accept `node.args.kwonlyargs` (and `kw_defaults`) in all five.

**C. debughelpers-to-helpers: exact import strings.**
1. Documented fix: replace `test_helpers_py_imports` with a parse-based check: helpers.py imports `DebugFilesKeyError` from `.debughelpers`, and the module imports cleanly. Our behavioral tests already require the moved functions to work.
2. Leave as is and document it: the task will have checker-induced false failures, which the false-acceptance and visible-vs-held-out analysis must account for.
3. Drop the task.

*Phase 2 adds evidence here:* whether a reference that satisfies all 25 strings can import at all (`from .blueprints import Blueprint` at the top of helpers.py may be circular).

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
