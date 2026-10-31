# Candidate next dataset: a small RefactorBench subset

Inspected during the pilot, October 17, 2026. This is a preparation note, not another executed experiment.

The public [RefactorBench repository](https://github.com/microsoft/RefactorBench) contains task descriptions and repository-specific checkers. API directory inventories are saved in benchmark_inventory.json and benchmark_candidates.json. Three Requests checkers were read without executing them or installing a repository:

- [Cookie utility migration](https://github.com/microsoft/RefactorBench/blob/main/tests/requests_refactor/cookie-utils.py): checks a class, moved functions, imports, and call syntax across several files. This is a candidate for more distributed migration work than a four-file toy interface.
- [Encoding helper parameter](https://github.com/microsoft/RefactorBench/blob/main/tests/requests_refactor/get-encoding-from-headers.py): examines the added parameter and call-site keyword values.
- [Proxy-resolution parameter](https://github.com/microsoft/RefactorBench/blob/main/tests/requests_refactor/resolve-proxies.py): checks function signature and a call-site argument using syntax trees.

These examples establish a concrete task/evaluator entry point, not behavioral correctness or easy installation. Some checks inspect a parameter's presence rather than its runtime type or behavior. A dummy implementation could satisfy a structural condition while breaking the library. Any final-project subset needs behavioral tests in addition to those structural checks, fixed source revisions, and verified reference acceptance.

Do not choose a task merely because it produces a favorable recovery result. Select by predeclared scope and execution cost; include failures and successes from the fixed worker. Examine actual failed checkpoints before fitting a controller. The pilot's two-file-per-step action restriction should not carry over silently to a normal repository agent.

A reasonable next gate is a few larger, published tasks with ordinary bounded tool access and natural intermediate failures. Fix either the task complexity or the worker capability at a time, so the reason a ceiling disappears is interpretable. The next collection should budget tokens/cost prospectively and include a visible-test stopping rule as a strong baseline.
