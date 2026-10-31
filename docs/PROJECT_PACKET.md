# CS 238 teammate packet

Prepared October 18, 2026. Exploratory handoff, not a submitted proposal.

## The project in five minutes

# When Is an Agent's Progress Worth Preserving?

Budget-aware recovery for Python refactoring | Three-person CS 238 project | October 18, 2026

### The question

When a coding agent makes slow or inconsistent progress, should it continue, start a fresh conversation using its existing code, roll back to an earlier checkpoint, or restart? We want to choose using observable evidence and the remaining computation budget.

Example: an agent has changed a library interface but keeps breaking its callers. A fresh conversation might preserve useful code while escaping an unhelpful approach. A restart might help when the implementation itself is flawed, but consume the remaining budget before finishing. These are hypotheses to test.

### Why this fits CS 238

The controller allocates computation under uncertainty. It observes tests, edits, history, and budget, but cannot directly observe future success under each intervention. We can formulate a small Bayesian decision problem; a sequential POMDP is an extension if the data supports it. We do not need to train a language model.

### What we would contribute

A controlled comparison of artifact and context recovery on executable Python refactors, followed by a simple budget-aware policy if intervention outcomes vary predictably. The contribution is careful modeling and evaluation in a bounded setting. Recovery, rollback, and budget routing already have close prior work; we should not claim to invent them.

### Current recommendation

Proceed as a three-person team, with a real-task feasibility gate before committing to a learned controller. The completed toy pilot validated the collection setup but did not produce genuinely stuck states. A convincing negative result or a simple heuristic beating a complex policy can still answer the research question.

### Scope boundary

One worker model, one language, bounded multi-file refactoring tasks, four precisely defined interventions, and explicit stopping. Defer model routing, fine-tuning, production deployments, profiler scheduling, and arbitrary whole-repository migrations.

## The experiment and decision model

### Four interventions at the same checkpoint

| Action | Files | Observable interaction history |
| --- | --- | --- |
| Continue | Current checkpoint | Current history |
| Reset context | Current checkpoint | Fresh task + fixed state description |
| Roll back | Predetermined earlier checkpoint | Matching earlier history |
| Restart | Initial task files | Fresh original task |

Use the same worker and tool access in every arm. Always expose the actual restored files. Fix rollback selection before collection. Record restoration overhead; do not give a branch extra computation to compensate for lost progress. These actions compare operational choices, not perfectly isolated causal effects of code versus memory.

### A small model before a large planner

Let x summarize accessible evidence and B the remaining budget. Estimate each action's probability of accepted completion within B, using development tasks only. A small Bayesian action-value model can choose the action with highest expected acceptance minus a predeclared computation penalty. Include stop-and-submit or stop-without-success as explicit choices.

Candidate features: visible-test pass count and its recent change, steps since visible progress, repeated error categories, extent of recent edits, and remaining budget. Do not supply hidden acceptance, reference patches, or future branch outcomes to the controller. A label such as "irrecoverable" is not directly observed ground truth.

### Baselines and outcomes

Compare ordinary continuation with visible-test stopping, each fixed recovery action with the same stopping rule, a predeclared stagnation heuristic, and the proposed policy. Report held-out structural plus behavioral acceptance at predeclared budgets, actual computation used, visible-pass/hidden-fail cases, and damage caused by intervention on successful checkpoints.

Equal call counts are not equal token or dollar budgets. Define one primary resource measure prospectively, account for prompts, outputs, controller decisions, tests and restoration, and log the others separately. Compare deployed policy cost separately from the research cost of generating every counterfactual branch.

### Evaluation discipline

Split by independent task family or repository before policy tuning. Keep related refactors and repeated checkpoints together. Repeat stochastic rollouts, aggregate comparisons at the independent task level, and report uncertainty without treating many checkpoints from one task as many independent tasks. An oracle using branch outcomes is only a hindsight diagnostic.

## What has actually been run

### Completed development pilot

Six synthetic miniature codebases, all in the same tuple/dict-to-frozen-record refactoring family. One fixed gpt-6-astra worker at low reasoning effort. Two prefix edit steps, then four branches with two further steps each; at most two file replacements per step. Each prompt included the full current source and selected serialized history.

| Recovery action | Accepted / 6 after two steps |
| --- | --- |
| Continue | 6 / 6 |
| Reset context | 6 / 6 |
| Roll back | 6 / 6 |
| Restart (corrected evaluator) | 6 / 6 |

Crucially, all six prefix artifacts were already accepted before recovery began. The study therefore did not test escape from genuine failures. There was one stochastic draw per action. These results establish neither action equivalence nor a useful recovery policy.

### A preserved instrumentation error

The original restart result was 5/6 because a static guard rejected a normal frozen-dataclass initialization idiom that the task did not prohibit. The unchanged first response was reevaluated after correcting the guard; one affected continuation was rerun and passed. Original and corrected records, prompts, and deviations are included.

### Usage and interpretation

The main collection used 60 worker calls; the correction used one more. Those 61 experimental calls reported 365,645 input-plus-output tokens. A separate setup probe brings the total to 62 calls and 374,813 reported tokens. This was signed-in plan usage, not a measured dollar bill. One prefix wall-time record is missing.

Snapshot/history checks and prompt separation passed. No policy or POMDP was fitted. The full-source observation, small shared-author fixtures, restrictive edit cap, and lack of independent semantic review limit what we can infer. A stop-on-visible-pass baseline would already have stopped at accepted artifacts in all six examples.

### What this gives the team

A working collection pattern, inspectable traces, evaluator checks, and an honest design lesson: harder natural checkpoints and stronger behavioral evaluation come before controller complexity. The next external benchmark has been inspected but has not been installed or executed.

## The next experiment and feasibility gate

### First working cycle: proposed, not yet executed

1. Preselect about six published multi-file Python refactoring tasks using scope and execution cost, not observed recovery outcomes. RefactorBench Requests tasks are concrete candidates. Pin source revisions, inspect task availability and licensing, validate a trusted solution, and add behavioral tests alongside structural checks.

2. Run one fixed worker with normal bounded edit/test tools in disposable isolated workspaces. Save files and observable history at scheduled checkpoints. Keep hidden tests outside the worker environment. Verify byte-for-byte restoration and that each restored history matches its files.

3. Seek natural unsolved intermediate states while retaining successful controls. Start with roughly 6-10 scheduled checkpoints distributed across the tasks. Branch each into four actions with two stochastic repetitions at one declared future budget: 48-80 branch rollouts, plus prefix collection. This is a feasibility target, not an adequate final sample-size claim.

4. Measure one-task cost before launching the batch. Freeze a total usage ceiling, per-run cap, stopping rule, budget accounting, and infrastructure-error handling. Stop or resize the batch before crossing the ceiling. Exact final task counts, repetitions and budget levels depend on these measurements.

### Decide using the evidence

| Observed condition | Next decision |
| --- | --- |
| Natural failures, useful action variation, reliable checks | Expand data; test simple policy before planner |
| Failures, but one action consistently sufficient | Keep comparison; prefer simple baseline |
| All checkpoints solved or all hopeless | Change task difficulty or worker capability |
| Evaluator or restoration unreliable | Repair environment before more rollouts |

A single action disagreement is insufficient evidence for learning. Inspect causes, repeat it, and ask whether information available at decision time predicts the difference on other tasks. Do not manufacture bad histories or select only favorable failures to rescue the hypothesis.

### Fallback and proposal commitment

If recovery data remains uninformative after a bounded attempt, consider adaptive search allocation around the local Project 1 K2 code. That requires a genuine new search-control contribution, explicit computation cost, and staff guidance on reuse. For now, the proposal should commit to the recovery question and evaluation design, while keeping the learned policy conditional.

## Three-person plan and kickoff

| Owner (assign together) | Primary deliverable | Cross-check |
| --- | --- | --- |
| A: tasks and evaluation | Pinned tasks; trusted solutions; structural + behavioral tests | B reproduces task setup |
| B: worker and recovery | Fixed worker; snapshots; restores; usage ledger; isolation | C checks trace restoration |
| C: decision model and analysis | Formal model; baselines; task split; uncertainty analysis | A checks hidden-label separation |

Everyone reads sampled trajectories, reviews validity, and helps write the report. Roles are proposed rather than assigned to specific people; Joseph can choose based on interest. Extra capacity should buy independent tasks and repeated trials before extra modeling complexity.

### First-week deliverables (relative to kickoff)

Days 1-2: A proves one task and its evaluator; B demonstrates one faithful restore; C writes the observable state, objective and baseline rules. Days 3-4: jointly inspect one complete four-arm trial and measured usage. Days 5-7: run the bounded feasibility batch, record a go/simplify/change decision, and freeze the proposal scope. These are planning targets, not course deadlines.

### A 30-minute kickoff

Agree on the research question and read the pilot caveats (5 min). Choose roles and first task (10 min). Set the usage ceiling, resource measure and feasibility gate (10 min). Assign the first concrete deliverables and next meeting (5 min). Do not assume that a positive recovery effect has already been found.

### Reading order

- [Course project requirements](https://aa228.stanford.edu/final-project/)

- [RefactorBench: task and evaluator entry point](https://github.com/microsoft/RefactorBench)

- [Rollback-Induced Reflection: close recovery prior work](https://arxiv.org/abs/2609.18304)

- [ARCHER: budget-aware recovery/routing comparison](https://github.com/Qijia-He/ARCHER)

The included literature note gives reading depth and caveats. Its no-worker statement describes the pre-pilot literature phase only. CodeRescue is withdrawn; do not use its empirical claims as established support. Check current source versions before the final literature comparison.

### AI assistance and course policy

This packet, synthetic fixtures, and pilot instrumentation were prepared with Codex assistance. The course homepage says all course code must be typed by hand and reports must disclose AI use. Ask staff how exploratory AI-written harnesses and model-generated experimental subject code should be handled; do not represent these artifacts as student-authored submission code. Course homepage: https://aa228.stanford.edu/
