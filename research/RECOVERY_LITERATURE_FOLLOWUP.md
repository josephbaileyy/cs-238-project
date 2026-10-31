# Recovery literature and implementation feasibility follow-up

October 17, 2026. Focused primary-source review supporting [the recommendation](../docs/DECISION_MEMO.md). Readable full-text portions were inspected where available; third-party commentary was used only to discover primary sources, not to support technical conclusions.

| Primary source | What was inspected | Consequence |
|---|---|---|
| [ARCHER](https://github.com/Qijia-He/ARCHER) | Author README and recovery-action definitions | Reflection/replan/escalation under budget is close prior work; copying that comparison would be a replication |
| [CodeRescue](https://arxiv.org/abs/2607.19338) | Current abstract, withdrawal notice, author-code link | Explicitly distinguish the withdrawn record from the current repository; do not cite reported results as independent confirmation |
| [Rollback-Induced Reflection](https://arxiv.org/html/2609.18304v1) | Formulation, recovery framework, experiment and ablation sections | Recovery timing, checkpoint selection, retained memory, and budget comparisons already appear together; our controlled setup is an application/extension, not proof of a new category |
| [DARC](https://arxiv.org/abs/2608.11772) | Abstract | Diagnosis-conditioned recovery is established nearby work; its abstract alone does not support a detailed implementation comparison |
| [BAGEN](https://arxiv.org/html/2606.00198v1) | Formulation, rollout-replay protocol, budget-estimation discussion | Separate forecasting a fixed continuation from estimating intervention benefits; account for assessment overhead in an online policy |
| [Agent-repair](https://github.com/kishormorol/agent-repair) | Indexed author README and research records; direct raw-file requests failed | Reports no clear uncertainty-policy advantage; a reason to include simple controls, not evidence that recovery is futile |
| [RefactorBench](https://arxiv.org/abs/2503.07832), [paper](https://openreview.net/pdf?id=ZjsHNRxH2Q), [author repository](https://github.com/microsoft/RefactorBench) | Abstract, task/test description, repository README | Multi-file tasks and structural checks are available, but acceptance should include behavior for our task definition. Repository is archived; large snapshots may create setup overhead |
| [SWE-smith](https://github.com/SWE-bench/SWE-smith) | Author README | Docker requirement, Ubuntu development target, and no planned macOS support make it a poor default first setup on this Mac |
| [mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent) | README architecture description | Linear history and independent shell commands make an inspectable scaffold plausible. Reading the README does not validate checkpointing or provide isolation |
| [BugsInPy](https://github.com/soarsmu/BugsInPy), [author paper](https://arxiv.org/abs/2401.15481) | README and paper abstract | Alternative bug-fix corpus with faulty/fixed revisions and triggering tests; not itself a collection of failed agent checkpoints |
| [SWE Refactor Bench](https://arxiv.org/html/2608.23564v1) | Formulation and evaluation discussion | Existing whole-repository migration scope is considerably larger than the proposed first pilot |
| [Principles of metareasoning](https://www.sciencedirect.com/science/article/pii/000437029190015C) | Publisher abstract | The course framing is decision-theoretic allocation of computation, with uncertain computational outcomes |
| [Optimal Speedup of Las Vegas Algorithms](https://www.cs.utexas.edu/~diz/pubs/speedup.pdf) | Author-hosted abstract/formulation | Useful restart background; its guarantees do not transfer to a heuristic search or agent without matching assumptions |

No external agent framework was installed, no model worker was launched, no API costs were incurred, and no published benchmark was reproduced in this follow-up. The only execution probe used the existing local Project 1 scoring/search functions. A temporary dependency environment was resolved through uv's cache; the coursework source was not edited.

The technical recommendation remains conditional on the empirical question the pilot must answer: do affordable, faithfully restored checkpoints exhibit meaningful differences between recovery actions? Literature and a fast local scorer cannot answer that question by themselves.
