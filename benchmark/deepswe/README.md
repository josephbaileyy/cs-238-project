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

## Decision-point collection (Nov 29)

`harness/deepswe.py` runs the 20 screened tasks (`screen_tasks.txt`, copied to `tasks/` from DeepSWE at 0b9fabb,
Apache-2.0, licence in `tasks/LICENSE`) through the same runner as SWE-bench Pro. Settings are in the
`[deepswe]` table of `harness/config/pilot.toml`: 60-step cap, decision points at 20 and 40, 20-step branches,
32k output tokens, 4 CPUs, amd64 under emulation. No visible tests. Output: `runs/deepswe-full/`.

    python -m harness.deepswe batch --stage full --jobs 3 --plan
