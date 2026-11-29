# DeepSWE trial scripts (Nov 29)

AI-assisted (Claude). Exploratory: checks whether DeepSWE (github.com/datacurve-ai/deep-swe, 113 original tasks,
Harbor format, amd64 images) could give harder, uncontaminated tasks. Not part of the harness.

- `oracle.sh TASK SRC OUT`: free check. Grades the reference fix and the empty patch with the task's own
  `tests/test.sh` in a pristine container. The fix must get reward 1 and the empty patch reward 0.
- `trial.py MODEL OUTDIR TASK...`: mini-swe-agent (its SWE-bench prompt, cwd /app), 250-step limit, per-task cost
  limit, 120 s per command, 32k output tokens, no network, amd64 under emulation. Grades the working tree
  against the base commit (DeepSWE itself grades committed work only). Appends every call to `spend/ledger.jsonl`.
  It expects a DeepSWE checkout next to its own folder (`../deepswe-src`).

Results: `results/deepswe/`.
