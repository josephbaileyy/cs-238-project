# RefactorBench feasibility probe — protocol (written before any runs)

Date: 2026-11-02. Exploratory, AI-written (Claude Code), not course submission code.

## Question
Does a fixed worker on real RefactorBench tasks produce *natural unsolved checkpoints*
(the thing the toy pilot lacked), and what does one task cost?

## Fixed choices
- Source: microsoft/RefactorBench @ 210b2d15a373ad265aa721f70199c9962d7de069, `requests_refactor` (requests 2.32.3).
- Tasks (selected by rule before running: the three named in `pilot/NEXT_DATASET.md`
  plus the two file-moving tasks, for multi-file scope; not chosen by outcome):
  1. new-cookie-utils-class
  2. add-log-parameter-get-encoding-from-headers
  3. add-log-parameter-resolve-proxies
  4. move-hooks-sessions
  5. split-warnings-exceptions
- Prompt: RefactorBench `base_problems` text verbatim, plus a fixed harness preamble.
- Worker: `claude -p`, model `haiku`, tools limited to Read/Edit/Write/Glob/Grep inside the
  workspace and `python -m pytest` via Bash. No web, no subagents, no user settings/MCP.
- Schedule: up to 3 intervals of 12 agent turns each. A checkpoint (git commit) is taken
  after every interval. If the worker ends an interval claiming completion, the run stops.
  Later intervals resume the same session with a fixed "continue" message (= the
  `continue` action). No branching to other actions in this probe.
- 1 repetition per task.

## Measures at each checkpoint
- **Hidden structural acceptance**: RefactorBench checker, run outside the workspace's view.
- **Behavioral**: the repo's own pytest suite; pass = no more failures+errors than the
  unmodified baseline and no collection errors.
- **Accepted** = structural AND behavioral.
- Usage: tokens and cost as reported by the CLI; wall time.

## Interpretation rule (fixed in advance)
- All tasks accepted at checkpoint 1 → too easy for recovery study at this worker/budget.
- Some tasks unaccepted at an intermediate checkpoint → natural failures exist; look at
  whether later continuation fixed them.
- Structural pass + behavioral fail (or vice versa) cases are reported separately.

## Deviations (recorded after runs)
1. **File deletion was impossible in v1.** The tool whitelist had no way to delete files, so
   `move-hooks-sessions` could not remove `hooks.py` (worker tried `rm`, denied). Added
   `Bash(rm src/*)`/`Bash(rm tests/*)` and re-ran that task only. v1 result kept in
   `runs/_v1_move-hooks-sessions/`. Other tasks were not re-run.
2. **Turn cap is approximate.** `--max-turns 12` stopped some rounds at 13 turns, but rounds that
   finished on their own reported 15–18, and resumed rounds report a cumulative-looking count.
   Rounds are therefore not equal budgets; a real harness should cap by tokens.
3. **v2 delete fix was ineffective**: the worker chained `rm` with `&&`, and compound commands are
   denied unless every part is allowed. v3 adds one preamble line telling the worker to run `rm`
   standalone, and re-runs `move-hooks-sessions` only. v2 kept in `runs/_v2_move-hooks-sessions/`.
4. **Done-detection bug**: "...I'm not ending with DONE." was counted as a completion claim.
   Fixed to require a final line of exactly `DONE`; earlier runs re-checked by hand in the report.
