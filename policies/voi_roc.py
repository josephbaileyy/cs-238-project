"""Per-point scores behind the done-detection AUCs (Section 3.3, ROC figure fig:roc). Offline, no model calls;
needs the run data (runs/). AI-generated (Claude), Dec 7.

    ~/.cache/cs238/venvs/harness/bin/python -m policies.voi_roc [OUT_JSON]

Rebuilds the per-point 'done' scores at unsubmitted decision points the way policies/voi.py
detect_section does (leave-one-task-out naive Bayes over all observations, and the fixed
'visible tests pass' signal), checks the AUCs and bootstrap intervals equal results/voi/results.json
exactly and the paper's rounded values, and writes {dataset: {task, done, all_observations,
visible tests pass}} to results/voi/roc_points.json for docs/final_report/make_figures.py fig_roc."""
import json, sys
from pathlib import Path
from policies import voi

REPO = Path(voi.REPO)
R = json.loads((REPO / "results/voi/results.json").read_text())["datasets"]
PUB = {"nov25-dev": (0.44, (0.21, 0.71)), "swepro-hard": (0.58, (0.32, 0.82)), "swepro-hard2": (0.72, (0.53, 0.88))}
PUB_VIS = {"nov25-dev": 0.43, "swepro-hard": 0.36, "swepro-hard2": 0.42}   # fig:roc; text says 0.36 to 0.43
VIS = "visible tests pass"
out, VAUC = {}, {}
for n in PUB:
    assert voi.spec(n)["train"] is None, n
    rows = voi.detect_rows(n)
    pop = voi.population(rows, "done")
    loo = [voi.nb_scores([x for x in pop if x["task"] != r["task"]], [r], "done")[0] for r in pop]
    vis = [voi.FIXED_SIGNALS["done"][VIS](r["pt"].f) for r in pop]
    y = [bool(r["done"]) for r in pop]
    for r, s, v in zip(pop, loo, vis):
        r["loo_done"], r["_sig"] = s, v
    a_all, a_vis = voi.auc(loo, y), voi.auc(vis, y)
    ci_all, ci_vis = voi.auc_ci(pop, "loo_done", "done"), voi.auc_ci(pop, "_sig", "done")
    J = R[n]["detect"]["done"]
    # exact equality with results.json (same code, same seed)
    assert ci_all == J["nb_out_of_sample"], (n, ci_all, J["nb_out_of_sample"])
    assert ci_vis == J["fixed"][VIS], (n, ci_vis, J["fixed"][VIS])
    # rounded equality with the paper
    assert f"{a_all:.2f}" == f"{PUB[n][0]:.2f}", (n, a_all)
    assert tuple(f"{c:.2f}" for c in ci_all["ci"]) == tuple(f"{c:.2f}" for c in PUB[n][1]), (n, ci_all["ci"])
    assert f"{a_vis:.2f}" == f"{PUB_VIS[n]:.2f}", (n, a_vis)
    print(f"{n}: {len(pop)} points, {sum(y)} done, {len(set(r['task'] for r in pop))} tasks; "
          f"all obs AUC {a_all:.4f} [{ci_all['ci'][0]:.4f}, {ci_all['ci'][1]:.4f}]; "
          f"visible AUC {a_vis:.4f} [{ci_vis['ci'][0]:.4f}, {ci_vis['ci'][1]:.4f}]; "
          f"visible values {sorted(set(vis))}, distinct NB scores {len(set(round(s, 12) for s in loo))}")
    out[n] = {"task": [r["task"] for r in pop], "done": y, "all_observations": loo, VIS: vis}
    VAUC[n] = a_vis
lo, hi = min(VAUC.values()), max(VAUC.values())
assert (f"{lo:.2f}", f"{hi:.2f}") == ("0.36", "0.43"), (lo, hi)
print(f"visible-tests AUC range {lo:.2f} to {hi:.2f} (paper: 0.36 to 0.43)")
path = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "results/voi/roc_points.json"
path.write_text(json.dumps(out, indent=1))
print("wrote", path)
