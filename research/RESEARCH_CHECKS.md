# Research checks and evidence boundaries

For the later directory review and closer recovery literature, see [the follow-up research record](RECOVERY_LITERATURE_FOLLOWUP.md) and [current recommendation](../docs/DECISION_MEMO.md). The desk-review account below describes the initial pass; a subsequent read-only local search probe is recorded in LOCAL_FEASIBILITY.json.

Primary-source desk review, October 17, 2026. Links were inspected through web search/open. No benchmark was installed or run; no paid model calls, data collection, or production research changes occurred. This is a focused feasibility review, not an exhaustive literature survey.

| Source | What was verified | Implication for the project |
|---|---|---|
| [CS 238 final project](https://aa228.stanford.edu/final-project/) | Research and tool/demo routes; quantitative assessment; proposal and final formats | Every candidate needs decisions, uncertainty, and measured outcomes |
| [Course home](https://aa228.stanford.edu/#llm-usage-policy) | Hand-typed course code and AI disclosure policy | Planning assistance should be disclosed; student implementation must follow policy |
| [Past projects](https://aa228.stanford.edu/old-projects/) | Broad range of application domains, including agent monitoring, tutoring, scheduling, and games | Domain similarity is acceptable; project titles alone establish neither novelty nor quality |
| [Agent-repair README](https://github.com/kishormorol/agent-repair/blob/main/README.md) | Public research code comparing repair and restart; reports no clear advantage for its tested uncertainty policy | Reproduce or extend carefully; absence of significance does not establish equivalence |
| [Rollback-Induced Reflection](https://arxiv.org/abs/2609.18304) | Recent preprint combining rollback and retained knowledge | Generic rollback framing is already occupied; diagnostic-value question remains a candidate to test |
| [PerfAgent](https://arxiv.org/abs/2607.19653) | Profiler-guided optimization workflow with verification | “Does profiling help?” is too close to existing work for a novelty claim |
| [SWE-fficiency](https://proceedings.mlr.press/v306/ma26l.html) | Repository optimization benchmark with correctness and speedup evaluation; software link provided | Candidate tasks exist; local cost and installation remain unknown |
| [Bayesian Adaptive Exploration](https://arxiv.org/abs/astro-ph/0409386) | Bayesian sequential observation design with astronomy examples | Cite direct prior work for adaptive telescope scheduling |
| [NASA TESS data products](https://heasarc.gsfc.nasa.gov/docs/tess/data-products.html) | Light curves contain flux and uncertainties at recorded cadences | Supports discrete archival replay, not arbitrary new measured observations |
| [MR-SUR](https://arxiv.org/abs/2007.13553) | Sequential multi-fidelity sampling using uncertainty reduction relative to cost | Possible acquisition baseline; does not confer validity on adaptively selected scientific conclusions |
| [AdaFrame](https://openaccess.thecvf.com/content_CVPR_2019/html/Wu_AdaFrame_Adaptive_Frame_Selection_for_Fast_Video_Recognition_CVPR_2019_paper.html) | Adaptive frame selection and utility-based lookahead | Keep the vision component fixed to isolate the course decision policy |
| [AthleticsPose paper](https://arxiv.org/abs/2507.12905) and [author repository](https://github.com/SZucchini/AthleticsPose) | Sports pose data/checkpoints exist; original video release is explicitly excluded | Inspect pose-data schema before committing; raw-video task needs another source |
| [SciFact](https://aclanthology.org/2020.emnlp-main.609/) | Public scientific claims with evidence abstracts and rationales | A bounded evidence-acquisition environment is plausible; labels are not universal truth |
| [Faster Teaching via POMDP Planning](https://onlinelibrary.wiley.com/doi/10.1111/cogs.12290) | Teaching-action planning under an uncertain learner state | Direct precedent for practice scheduling; new human learning effects would require data |
| [PaperBench](https://arxiv.org/abs/2504.01848) | Research-replication benchmark with detailed rubrics | Useful background; whole-paper reproduction is larger than the proposed first study |

The project-specification link to a proposal-expectations PDF returned a Drive wrapper without readable content. Do not assume that supplemental guidance has been checked. The first direct open of the agent-repair repository failed; search recovered its README and project records, which supplied the cited evidence.

## Unresolved checks before choosing

- Recovery: faithful reset semantics, natural failure diversity, worker access/cost, and a current close-prior-work read beyond abstracts/README.
- Telescope: actual alias regime, posterior computation cost, selected target/data availability, and honest ground-based visibility/noise assumptions.
- Validation: trustworthy truth model, complementary diagnostics, separation of diagnosis from guarantees, and scope/overlap agreement if extending research.
- Profiling: benchmark setup on available hardware, timing stability, independent correctness checks, and whether profile cost can change the best action.
- Hurdling: released data schema, event labels, and whether the chosen observation problem can be evaluated without unavailable videos.
- Citation checking: verifier quality/calibration and a split that prevents evidence leakage.
- Practice: sensitivity to a plausible family of learner models; simulator evidence is not a human outcome.
- Routing: current related work and affordable objectively graded tasks.

All proposed method comparisons, rankings, pilot sizes, formulations, and failure examples are original planning suggestions in this review. They are not findings from the cited sources and have not been experimentally validated.
