# Recovery pilot: collection works, but the initial tasks are too easy

October 17, 2026, Pacific time. **The pilot does not yet justify training a budget-aware recovery controller.** The six small development fixtures were already correct before intervention. After correcting one instrumentation-induced feedback error, every recovery branch also passed. The next useful experiment needs natural, unsolved intermediate states on larger tasks.

## Results

| Intervention | Accepted after two recovery steps | Original, uncorrected result |
|---|---:|---:|
| Continue with current files and history | 6/6 | 6/6 |
| Fresh context with current files | 6/6 | 6/6 |
| Roll back files and matching history one step | 6/6 | 6/6 |
| Restart from the original files | 6/6 | 5/6 |

All **6/6 common-prefix artifacts passed both visible and held-out checks** after the initial two steps. There were no corrected final-outcome disagreements between actions and no final visible-pass/hidden-fail cases. These are six synthetic examples with one draw per action, not evidence of statistical equivalence or a general success rate.

The original failed restart used the normal Python `object.__setattr__` idiom to initialize a frozen dataclass. The collector's static guard rejected it even though the task contract did not forbid it. The worker then spent its remaining step addressing that restriction rather than updating consumers. This was an instrumentation artifact, not evidence of an inferior restart policy.

I preserved the original 60-call collection. The guard was corrected, the unchanged first response was reevaluated, and only the affected second response was regenerated using the corrected visible feedback. That continuation passed. [The deviation record](DEVIATIONS.md), [original summary](uncorrected_summary.json), and [correction ledger](correction.json) remain available. No other unfavorable worker output was removed or regenerated.

## What ran

- Six AI-authored miniature codebases covering statistics, CSV ledger arithmetic, shortest paths, query parsing, configuration snapshots, and Bayesian scoring. All are instances of the same broad tuple/dict-to-frozen-record refactoring family. They are not six independent real repositories.
- One fixed worker: `gpt-6-astra`, low reasoning effort, accessed through the installed signed-in CLI. No fine-tuning, worker substitution, or auxiliary diagnosis model.
- Two initial edit steps, followed by four branches with two additional steps each. Each step permitted at most two file replacements. All intended solutions could be written in four replacements.
- Task, current source files, visible tests/results, and the selected serialized history were supplied in each observation. The worker did not use native shell tools, connectors, browsers, or delegation. This is a controlled edit-loop experiment, not a native CLI-session recovery experiment.
- Generated modules executed in temporary directories under a no-network/no-write macOS sandbox. Reference and held-out checks were absent from worker prompts and the candidate directory. The evaluator and restriction checks were validated before collection against trusted references and missed-caller mutants.

The [frozen protocol](PROTOCOL.md) records settings, randomization, budgets, and inference ceilings. [Fixture definitions](fixtures.py), [collector](harness.py), source fingerprints, prompts, responses, code snapshots, hashes, and test outcomes are saved for review. This instrumentation and the fixtures were generated with AI assistance; they should not be represented as student-authored course code.

The transport setup was checked against [official non-interactive-mode documentation](https://learn.chatgpt.com/docs/non-interactive-mode) and the [configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference).

## Budget and usage

The main collection used **60 experimental worker calls**. The correction used **one additional call**. Their combined reported input-plus-output usage was **365,645 tokens**. One separate transport-only setup call reported 9,168 tokens, bringing the recorded setup-plus-experiment total to **62 calls and 374,813 tokens**. Input counts include repeated context and cached input; these are usage records, not unique text quantities or a measured dollar bill.

All four arms had the same two-call allowance. They did not receive equal token or monetary budgets. Cache behavior and elapsed times varied, and one shared-prefix wall-time observation is missing following the initial logging correction. Therefore, the raw token/time differences should not be interpreted as validated cost savings or speed improvements. The full collection's branching cost is research overhead, not the deployment cost of one controller.

## What this establishes

The setup can collect bounded model edits, provide visible feedback, keep held-out scoring out of observations, fork artifact/history states, and preserve the resulting traces. The reference implementations pass, incomplete caller migrations are detected, and snapshot/history checks pass. See [the audit](audit.json).

The strongest design lesson is to include a **stop-on-visible-pass baseline**. On these particular fixtures, it would have stopped after the two initial steps, at an artifact subsequently accepted by the held-out evaluator. More recovery was unnecessary. This observation does not guarantee that visible-test passing will safely imply correctness on future tasks.

At the first recovery-step endpoint, preserving progress looks better than restarting. The intended four-file change and two-file-per-step limit largely explain that result. It should not be advertised as evidence that the controller detected or escaped a bad trajectory.

## What remains untested

There is no evidence here about escaping genuinely stuck agents: all six intervention starting points were already accepted. The worker also saw the full current source at every step, which supplies strong re-grounding and reduces the stale-state problem the proposed research ultimately wants to study. Serialized observable history does not preserve native internal reasoning state, session caches, or a production agent's complete tool environment.

The fixtures and references share an authoring process, the behavioral tests are small, the experiment has no independent human semantic review, and each action was sampled once. The audit verifies collector invariants; it is not a proof that every possible refactor is correctly graded. The guard-induced false failure illustrates why validating only a single reference is insufficient to characterize all valid implementations.

No policy was trained, no POMDP model was fitted, and no held-out generalization or positive recovery-effect claim is supported.

## Recommendation for the project and proposal

**Keep the recovery question, but make the next gate a real-task data pilot.** I would not yet write a proposal promising that a learned planner improves recovery or saves a particular amount of compute.

Start with a small, preselected subset of published multi-file refactoring tasks and one fixed worker, using normal bounded edit/test tools. Capture scheduled intermediate checkpoints rather than selecting them using hidden final labels. Include successful checkpoints to measure harmful intervention, but collect enough natural unsolved states to make recovery meaningful. Use prospective token/cost limits, a fixed restore rule, and recorded restoration semantics.

The primary comparison should include visible-test stopping, ordinary continuation, fresh context preserving files, rollback, and restart. Repeat action comparisons before fitting a small decision model. If actions differ and the observable state contains useful signals, a Bayesian controller becomes justified. If a simple rule suffices, that is the appropriate result.

I inspected a concrete [RefactorBench entry point](NEXT_DATASET.md) during collection. Its Requests tasks provide distributed migration candidates, but the inspected checkers mostly verify syntax structure; behavioral checks and reference acceptance still need to be established. It has not been installed or run here. This is preparation for the next dataset decision, not another completed pilot.

## Artifacts

- [Corrected descriptive summary](summary.json), [per-task/action table](outcome_table.md), and [analysis-ready CSV](results.csv).
- [Original collection](runs/pilot-v1/results.json) and [corrected results](results_corrected.json).
- [Correction provenance](correction.json) and [instrumentation deviations](DEVIATIONS.md).
- [Protocol](PROTOCOL.md), [reference/mutant validation](validation.json), and [collector audit](audit.json).

To regenerate the descriptive outputs without spending model usage, run `python3 analyze.py` and `python3 audit.py` from this directory. Running `harness.py run` reuses recorded requests when they match; do not casually edit frozen fixtures or treat a modified collection as the same experiment.
