# Mutants (issue #5)

Incomplete or wrong edits that the held-out tests must reject, as in `pilot/validation.json`. Name: `<task>__<what is wrong>.patch`, each applied to the original snapshot. AI-assisted (Claude).

| Mutant | What is wrong | RefactorBench checker |
|---|---|---|
| `split-warnings-exceptions__naive-stdlib-shadowing` | Moves the classes but leaves `import warnings` in `requests/__init__.py`. Loading `requests.warnings` shadows the stdlib, so `import requests` fails | **passes 9/9** |
| `debughelpers-to-helpers.py__toplevel-imports-circular` | Moves the functions with top-level imports in helpers.py, causing a circular import, so `import flask` fails | **passes 5/5** |

More mutants (≥2 per task) are added with the behavioral tests.
