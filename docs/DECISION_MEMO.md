# Recommendation: budget-aware recovery for small Python refactoring agents

**Pilot update:** [The completed pilot](../pilot/REPORT.md) validated the collection setup but found a ceiling: all six synthetic fixtures were solved before intervention, and all corrected branches passed. A real-task pilot is needed before fitting a controller or claiming recovery gains. The memo below records the pre-pilot recommendation.

Pre-pilot assessment, October 17, 2026. This superseded the broad recovery sketch in the initial shortlist. I inspected the local code and data, ran a read-only probe of the existing K2 implementation, and checked closer primary-source literature. The subsequently completed language-model pilot is linked above; no learned controller has been evaluated.

**My recommendation is to keep agent recovery, but make it a controlled study of whether to preserve code, preserve context, or start over under a limited budget.** Use small, executable Python refactoring tasks. Treat the existing Project 1 program as a pilot seed, not the final dataset. A compact Bayesian controller is a reasonable target; training another large model is unnecessary.

The proposed title is **When Is an Agent's Progress Worth Preserving? Budget-Aware Recovery for Python Refactoring.** The central question is whether observable progress and remaining resources help choose a recovery intervention better than a fixed retry/reset rule. Buying extra diagnostics is a secondary extension, conditional on their cost and information value actually mattering.

## What is promising in this directory

| Local material | Concrete opportunity | Limitation |
|---|---|---|
| [Project 1 implementation](../AA228-CS238-Student/project1/project1.py) | Small numerical program with graph construction, loading, scoring, and output; a manageable refactoring pilot | One program does not supply independent evaluation tasks |
| [Restart loop](../AA228-CS238-Student/project1/project1.py) | Replace a fixed number of random restarts with budget-aware search control | A completed K2 run cannot improve by simply continuing it; a meaningful continuation action requires a changed search procedure |
| [Example checker](../AA228-CS238-Student/project1/check_score.py) and reference score | Cheap numerical anchor for validating an environment | Five lines and one supplied example are not a comprehensive semantic evaluator |
| [Project 1 write-up](../project1_writeup/README.tex) | Existing understanding of score decomposition, random orderings, and measured costs | Reported timings are historical, not new measurements or a final evaluation |
| Project 2 transition files | Small/medium/large offline decision problems for algorithm experiments | Fixed logs cannot tell us what an untried recovery action would have done |
| Course map and quiz preparation | Relevant background in value of information, Bayesian beliefs, and dynamic programming | These are learning resources rather than recovery trajectories or a benchmark |

The earlier [migration roadmap](../../fall-2026-projects/ROADMAP.md) is in the neighboring directory, not this directory. Its budget ledger and independent-check design remain useful. I would not inherit its whole multi-course program for the first recovery experiment.

### What I actually checked locally

Using the unmodified scoring and K2 functions, I evaluated the supplied example and 16 random orderings for each data file. I did not run the script's output-writing entry point.

| Dataset | Variables | Median duration of one K2 run plus score | Distinct scores among 16 runs |
|---|---:|---:|---:|
| small | 8 | 0.00195 seconds | 16 |
| medium | 13 | 0.0219 seconds | 16 |
| large | 50 | 0.665 seconds | 16 |

The example score differed from the supplied reference by about 2.84 × 10⁻¹⁴. These are one-machine feasibility measurements with a single random stream, not a performance study. Results and dependency versions are in [LOCAL_FEASIBILITY.json](../research/LOCAL_FEASIBILITY.json).

**What this establishes:** cheap execution and sensitivity to random orderings make this code useful for a numerical-task pilot and make adaptive search a plausible fallback. **What it does not establish:** that an agent will fail naturally, that one recovery action beats another, or that the existing checker establishes correctness over new refactors.

## Comparison after a closer look

| Candidate | Practical feasibility | Potential | Decision |
|---|---|---|---|
| **Recovery on small refactoring tasks** | Moderate; the evaluator and checkpoint collection are the main work | Strong match to your interests, natural resource decisions, interpretable empirical findings | **Recommend** |
| Adaptive restart/search allocation based on Project 1 | Highest local readiness and cheapest execution | Clean metareasoning study, but less about LLM agents and more closely tied to a completed assignment | Keep as fallback |
| Profiler scheduling for optimization agents | Moderate; correctness plus stable runtime creates two evaluators | Useful, but profiling and recovery together add confounders and recent profiler-agent work is close | Defer |
| Telescope scheduling | Good simulator feasibility; inference/noise modeling still needed | Strong physics alternative with a natural belief state | Good alternative if you change interests |
| Production validation-compute scheduling | Lower near-term readiness | Strong research connection, but ground truth and scientific calibration complicate the objective | Do not make this the first environment |

These are qualitative judgments, not measured rankings. Recovery is not the lowest-effort option. I recommend it because it best balances your interest with a bounded experiment and useful longer-term questions.

## The precise recovery experiment

At a declared checkpoint, the system has partly completed a refactor. It knows the task, accessible checks, recent edits, and remaining budget. It does not know whether the current approach is still repairable within that budget.

Define four interventions precisely:

1. **Continue:** keep current files and the current interaction history; give the same worker one bounded work interval.
2. **Reset context:** keep current files, but use a fresh worker conversation containing the original task and a fixed-format description of the actual current state.
3. **Roll back:** restore one predetermined earlier file checkpoint and its matching interaction prefix, then resume. Fix restore-point selection initially so it does not become a second research project.
4. **Restart:** restore initial files and the original task in a fresh conversation.

The worker model, repair tools, and work-interval cap stay fixed. Policies may also stop and submit or abstain. The evaluator checks all terminal artifacts; it does not tell the controller when it should stop.

Reset context is important: it tests whether existing code can be useful even when the previous conversation is not. Rollback is a different operation, and its transcript must describe the restored files faithfully. A secondary controlled ablation can cross current/earlier files with full/fresh context to distinguish their effects; the four operational actions alone do not perfectly isolate those factors.

For reset and rollback, report exactly which observations survive. A standardized handoff should use only information available at the checkpoint, identify the artifact version to which observations apply, and require rechecking stale results. If an LLM generates that handoff, its cost counts. Use a simple programmatically assembled handoff first.

### Task and evaluator choice

Use a few small Python codebases with multi-file tasks and cheap CPU tests. Start with behavior-preserving interface refactors, such as extracting a scoring component into a module while updating its callers. Local K2 code is suitable for checking that the harness can preserve a numerical contract; it is not enough to support a general recovery claim.

Every task needs two kinds of acceptance:

- A structural requirement so an unchanged original program cannot pass merely by behaving as before.
- Behavioral checks on fixed and held-out inputs so a superficial rename or a hard-coded result cannot pass.

Visible tests give ordinary diagnostic feedback. Final checks remain outside the worker workspace and observations. Establish that a trusted solution passes and the original violates the intended structural requirement. Verify intended behavior changes against a written contract rather than blindly requiring equivalence everywhere.

Use planted faults only to debug instrumentation and test sensitivity. The main recovery evidence should come from naturally generated partial attempts. Do not create deliberately misleading histories or convenient fault classes and present success on them as real-world recovery.

### Course method

Treat the full history and artifact as a partially observed control process. For implementation, use a compact state summary: current check outcomes, whether the latest edit improved them, recent repeated errors, changed-file count, age/version of checks, and remaining resource budget. Test outcomes and pass fraction are imperfect signals of progress.

Estimate action-conditioned outcomes and costs on development tasks. A small probabilistic model with uncertainty is sufficient. Use a finite-horizon decision rule to compare recovery actions and a fixed reserve for final validation. A feature summary is an approximation, not a proof that the process is Markov. Avoid claiming that labels such as “irrecoverably wrong” are directly observed.

Start with a one-intervention Bayesian decision baseline; that is decision theory, not full POMDP planning. Then target two decision points with updated observations and short lookahead. If data cannot support a transition model, retain the simpler study and describe the limitation rather than fitting an elaborate POMDP to invented probabilities.

### Fair comparisons

Compare continuation, context reset, predetermined rollback, restart, a tuned progress-threshold heuristic, and the Bayesian policy. A larger-budget continuation arm can be informative, but does not replace equal-budget controls. A hindsight best-action curve is an upper bound, not an attainable policy or a training label available at deployment.

For checkpoint experiments, each action receives the same remaining resource allowance. Include the shared prefix in end-to-end cost reports. For the live controller evaluation, cap the complete task run prospectively, including worker calls, handoffs, planning, tests, resets, and final validation. Keep token/cost and wall-clock ledgers separately; an LLM call count alone misses the effect of shortening context.

Primary outcome: independently accepted completion by the budget limit. Also report false acceptance, cost, time, and the rate at which a policy discards useful work. Use paired task comparisons; all branches and repetitions from one task remain in the same split. If tasks share a codebase/template, account for that dependency and report per-project results.

Do not use hidden final failure labels to trigger recovery. Scheduled checkpoints or failures of visible tests are acceptable triggers. Evaluate successful or still-progressing checkpoints too: a failure-only study cannot measure harm from unnecessary recovery. A conditional failed-checkpoint result and an end-to-end controller result answer different questions.

## What the closer literature changes

The broad framing is already researched. A POMDP label, budget accounting, or a rollback tool does not by itself establish novelty.

- [ARCHER's author repository](https://github.com/Qijia-He/ARCHER) describes choosing reflection, replanning, or escalation after a coding failure. The linked [CodeRescue arXiv record](https://arxiv.org/abs/2607.19338) is withdrawn; it states an internal-review reason. Treat its results as author-reported, not independently established. This is close to generic budget-aware recovery routing.
- [Rollback-Induced Reflection](https://arxiv.org/html/2609.18304v1) already joins recovery timing, restore-point choice, and retained knowledge. It includes interaction-budget comparisons. We should not claim these ingredients are missing from prior work.
- [DARC](https://arxiv.org/abs/2608.11772) studies diagnosis-guided selective recovery. “Diagnose before recovering” is also not a new general principle.
- [BAGEN](https://arxiv.org/html/2606.00198v1) distinguishes remaining-budget prediction from task performance. Predicting how the current worker will finish is different from showing that an intervention improves the outcome.
- [Agent-repair](https://github.com/kishormorol/agent-repair) reports no clear superiority for its tested uncertainty-guided recovery policy. This cautions against assuming a sophisticated policy will beat restart.

**A defensible course contribution:** a reproducible, budget-matched comparison of recovery decisions in small Python refactors, with explicit context/file semantics and held-out evaluation. The interesting hypothesis is that visible progress is sometimes worth preserving and sometimes misleading, so recovery value changes with the remaining budget. A current search supports studying that hypothesis; it does not establish that no prior paper has tested it.

The [course specification](https://aa228.stanford.edu/final-project/) allows applying an existing approach and evaluating it. We do not need to promise a new general recovery framework. A publication extension would need stronger evidence, task diversity, and positioning after the pilot.

## Feasibility gates and cost

The hard part is trustworthy data, not implementing the small controller. Existing RefactorBench tasks are an external candidate, but their large repository snapshots and primarily structural tests need inspection. SWE-smith's authors document Linux/Docker requirements and no macOS support, making its full setup an unattractive first dependency here. A simple worker scaffold can record linear histories, but a local execution backend is not automatically an isolation boundary; eventual agent trials need disposable workspaces and appropriate execution isolation.

I would begin with **6–8 development tasks** and a bounded collection pilot. These are planning targets, not a sufficient final sample size:

1. Validate task contracts, acceptance checks, and byte-for-byte file restoration.
2. Run a fixed worker and collect predetermined checkpoints with mixed outcomes.
3. Branch a small set into the four interventions with matched future allowances.
4. Determine whether interventions differ, whether available evidence predicts those differences, and whether costs leave enough budget for recovery.
5. Only then freeze the final task count, budget points, and method complexity.

For scale, 24 evaluation tasks × 4 policies × 2 budgets × 2 repetitions already means 384 policy runs, before the development pilot. Comparing six policies would mean 576. These are arithmetic examples, not a recommended design. Multiply by the observed per-run cost and account for data collection separately. Repetitions improve precision about stochastic runs, not diversity of tasks; a small study should not promise to resolve a few percentage points of improvement.

The study is viable if different actions help on different accessible states and affordable budgets. If one action dominates, report that result and simplify the controller. If all tasks are solved immediately, change task difficulty or the worker before collecting a large dataset. If tests cannot establish acceptance or restoration is unreliable, fix the environment before comparing policies.

## Why the local search alternative remains valuable

An adaptive search project could choose among a fresh random ordering, local changes to a promising ordering, more computation on an unfinished search, or stopping. The objective would be score or held-out predictive quality under a computation budget. The local probe demonstrates cheap and variable outcomes, so this is a credible fallback.

However, the present K2 implementation finishes greedily for a fixed order. Repeating the same completed order is not meaningful continuation. Also, under a pure terminal-score objective, unused computation has no penalty and the best graph is retained; simply continuing independent restarts cannot worsen the incumbent. To make stopping nontrivial, include an explicit compute cost or a shared allocation budget. A restart schedule also cannot improve independent identically distributed completed trials merely by renaming them “adaptive.” Introduce a genuine continuation/portfolio choice and evaluate it fairly.

The classical [restart-strategy literature](https://www.cs.utexas.edu/~diz/pubs/speedup.pdf) is relevant background, but its Las Vegas assumptions do not directly describe this heuristic optimizer or an LLM worker. Any reuse of Project 1 should clearly identify the new final-project contribution and be discussed with staff.

**Decision:** choose the small-refactor recovery project. Keep Project 1 as the first harness seed and adaptive search as the low-cost fallback. The next proposal should commit to the problem, uncertainty, actions, and evaluation—not to a numerical gain, an untested dataset, or a large model-training program.
