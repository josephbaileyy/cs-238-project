"""The Dec 1 analyses on DeepSWE (Andres's collection: 20 tasks, 60-step cap, decision points at 20 and 40,
20-step branches). Offline, no model calls. AI-generated (Claude).

    python -m policies.deepswe          # -> results/deepswe/analysis/{REPORT.md,results.json}

DeepSWE is kept apart from the five datasets behind results/headroom, results/voi and the report's
numbers (it came in on Dec 1). This runs the same code on it:
- headroom: in-sample vs cross-fit oracle (policies.headroom);
- value of information for recovery vs stopping, and "done" detection (policies.voi, cross-checked
  against results/progress/deepswe-full);
- continue vs restart at equal step budget, computed here because policies.structure is written for
  the 30/10 schedule.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean

from . import headroom, voi
from .evaluate import _rows
from .progress import state_of

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "results" / "deepswe" / "analysis"
NAME = "deepswe-full"
REPORT = "results/progress/deepswe-full"
N_BOOT, SEED = 2000, 238
SHOW_LAMBDAS = ("0.0", "1.0", "3.0", "10.0")


def register() -> None:
    headroom.DATASETS.setdefault(NAME, {"report": REPORT, "supplements": None})


def cluster_ci(by_task: dict, n: int = N_BOOT, seed: int = SEED) -> list:
    """[mean over points, 2.5%, 97.5%]: tasks resampled with their points."""
    rng, tasks = random.Random(seed), sorted(by_task)
    pts = [x for t in tasks for x in by_task[t]]
    draws = []
    for _ in range(n):
        xs = [x for t in (rng.choice(tasks) for _ in tasks) for x in by_task[t]]
        draws.append(mean(xs))
    draws.sort()
    return [mean(pts), draws[int(0.025 * n)], draws[int(0.975 * n) - 1]]


def equal_budget(eps: list) -> dict:
    """continue_to_end - restart_full where both end at the step cap, and the early-submit points apart.

    Base run reaches cp40: at cp20, continue_to_end = the continue repeats at cp40 (both run to step 60;
    restart_full gets 40 steps); at cp40 both get 20 steps (restart_full there is restart).
    Base run submits early at t: always-continue rejects the submit and continues 20 steps (ends t + 20),
    while restart_full from cp20 ends at 60, so restart_full is longer there.
    """
    s = lambda ep, label, a: mean(o.success_fixed for o in ep.outcomes[(label, a)])   # noqa: E731
    equal, longer, done_cont = defaultdict(list), defaultdict(list), []
    rows = []
    for ep in eps:
        labels = [c["label"] for c in ep.checkpoints]
        states = {c["label"]: state_of(ep_stop(ep, c["label"])) for c in ep.checkpoints}
        last = labels[-1]
        cte = s(ep, last, "continue")
        for c in ep.checkpoints:
            lab = c["label"]
            rf = s(ep, lab, "restart_full")
            to_end = s(ep, lab, "continue") if lab == last else cte
            same = ep.checkpoints[-1]["label"] == "cp40"
            (equal if same else longer)[ep.task_id].append(to_end - rf)
            rows.append({"task": ep.task_id, "point": lab, "state": states[lab], "continue_to_end": to_end,
                         "restart_full": rf, "restart": s(ep, lab, "restart"), "equal_horizon": same})
            if states[lab] == "done":
                done_cont.append(s(ep, lab, "continue"))
    # tasks that only starting over solves (Andres, Dec 1): every continue/reset repeat fails, a restart passes
    # Distinct runs only: rows reused from another arm (restart_full = restart at cp40) are skipped.
    only_fresh = []
    for ep in eps:
        own = [r for r in _rows(ep.run_dir) if "reused_from" not in r and "heldout" in r]
        keep = [bool(r["heldout"]["all_passed_fixed"]) for r in own if r["action"] in ("continue", "reset_context")]
        fresh = [bool(r["heldout"]["all_passed_fixed"]) for r in own if r["action"] in ("restart", "restart_full")]
        if keep and not any(keep) and any(fresh):
            only_fresh.append({"task": ep.task_id, "fresh_pass": sum(fresh), "fresh_runs": len(fresh),
                               "keep_runs": len(keep)})
    return {"equal": {"points": sum(map(len, equal.values())), "tasks": len(equal), "diff": cluster_ci(equal)},
            "restart_full_longer": {"points": sum(map(len, longer.values())), "tasks": len(longer),
                                    "diff": cluster_ci(longer) if longer else None},
            "done_points": len(done_cont), "done_continue_success": mean(done_cont) if done_cont else None,
            "only_fresh": only_fresh, "rows": rows}


def ep_stop(ep, label: str) -> dict:
    """The held-out grade of the files at a decision point (its stop row)."""
    for r in _rows(ep.run_dir):
        if r["decision_point"] == label and r["action"] == "stop":
            return r["heldout"]
    raise ValueError(f"{ep.task_id}: no stop row at {label}")


def run() -> dict:
    register()
    ds = headroom.dataset(NAME)
    h = headroom.headroom(ds)
    v = voi.run_dataset(NAME)
    if v["reproduction"]["errors"]:
        raise AssertionError("voi differs from results/progress/deepswe-full:\n  " + "\n  ".join(v["reproduction"]["errors"]))
    b = v["bound"]["all"]["0.0"]
    if abs(b["cross_fit"] - h["means"]["oracle_cross_fit"]) > 1e-9 or abs(b["in_sample"] - h["means"]["oracle_in_sample"]) > 1e-9:
        raise AssertionError("voi and headroom disagree on the DeepSWE oracles")
    return {"dataset": NAME, "runs": ds["glob"], "tasks": len(ds["episodes"]), "headroom": h["means"],
            "all_fail": h["all_fail"], "bound": v["bound"]["all"], "voi": v["voi"], "detect": v["detect"],
            "state_counts": v["state_counts"], "decision_points": v["decision_points"],
            "reproduction_checks": v["reproduction"]["checked"], "equal_budget": equal_budget(ds["episodes"])}


def _ci(d) -> str:
    if isinstance(d, dict):
        d = [d["value"], *d["ci"]]
    return f"{d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}]"


def write(res: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=1, default=str))
    m, b0, eb = res["headroom"], res["bound"]["0.0"], res["equal_budget"]
    L = ["# DeepSWE: the Dec 1 analyses", "",
         f"AI-generated (Claude). Offline, no model calls. `python -m policies.deepswe` on `{res['runs']}` "
         f"({res['tasks']} tasks, {res['decision_points']} decision points; 60-step cap, decision points at 20 and 40, "
         "20-step branches). Same code as `results/headroom` and `results/voi`; the voi numbers are cross-checked against "
         f"`{REPORT}` ({res['reproduction_checks']} comparisons, all equal). Intervals: paired task bootstrap, 95%, "
         f"{N_BOOT:,} draws, seed {SEED}.", "",
         "## Bound on any policy (λ = 0)", "",
         "| | Success |", "|---|---:|",
         f"| always-continue | {m['always_continue']:.3f} |",
         f"| oracle, in-sample (choose and score on the same repeats) | {m['oracle_in_sample']:.3f} |",
         f"| oracle, cross-fit (choose on 2 repeats, score on the 3rd) | {m['oracle_cross_fit']:.3f} |",
         f"| oracle, cross-fit, ties go to continue | {m['oracle_cross_fit_ties_continue']:.3f} |", "",
         f"In-sample oracle − best baseline: {_ci(b0['in_sample_minus_B'])}. Cross-fit oracle − best baseline: "
         f"{_ci(b0['cross_fit_minus_B'])} (best baseline: {b0['best_baseline']}). Tasks where every action fails at "
         f"every decision point: {res['all_fail']['tasks_all_fail']} of {res['all_fail']['tasks']}.", "",
         "## Value of perfect state information (true progress state, chosen per state)", "",
         "| λ | Always-continue reward | Recovery: perfect state − always-continue | Stopping: perfect state − always-continue | Best observable (stopping) |",
         "|---|---:|---:|---:|---|"]
    for lam in SHOW_LAMBDAS:
        r, s = res["voi"]["recovery"][lam], res["voi"]["stop"][lam]
        bo = s.get("best_observable") or {}
        L.append(f"| {float(lam):g} | {r['AC']:.3f} | {_ci(r['true_state'])} | {_ci(s['true_state'])} | "
                 f"{bo.get('name', '-')} {bo.get('value', 0):+.3f} |")
    sc = res["state_counts"]
    L += ["", f"States at the decision points: {', '.join(f'{k} {v}' for k, v in sorted(sc.items()))}. "
          "Always-continue costs $" + f"{res['bound']['0.0']['AC'] - res['bound']['1.0']['AC']:.3f}"
          " per task on average (DeepSWE runs are long), so from λ ≈ 3 on, rules that ignore the state (stop or reset at a "
          "fixed point) do as well as perfect state information.", ""]
    dd = res["detect"]["done"]["nb_out_of_sample"]
    L += ["## Detecting \"already done\" (unsubmitted points, leave-one-task-out naive Bayes)", "",
          f"AUC {dd['auc']:.2f} [{dd['ci'][0]:.2f}, {dd['ci'][1]:.2f}] ({dd['positives']} done of {dd['points']} points). "
          "The harness ran no visible tests on DeepSWE (every decision point is `no_tests`), so the controller sees only "
          "the agent's own commands and whether it submitted.", "",
          "## Continue vs full restart at equal step budget", "",
          f"Equal horizon (base run reached step 40; both arms may run to step 60): continue_to_end − restart_full "
          f"{_ci(eb['equal']['diff'])} ({eb['equal']['points']} points, {eb['equal']['tasks']} tasks).",
          f"restart_full longer (base run submitted early; restart_full gets more steps): "
          f"{_ci(eb['restart_full_longer']['diff']) if eb['restart_full_longer']['diff'] else '-'} "
          f"({eb['restart_full_longer']['points']} points, {eb['restart_full_longer']['tasks']} tasks).",
          f"Continue from a solved state: success {eb['done_continue_success']:.3f} over {eb['done_points']} points.", "",
          f"Tasks that only starting over solves (every continue/reset repeat fails, some restart passes): "
          f"{len(eb['only_fresh'])}: " + ", ".join(f"{r['task']} ({r['fresh_pass']}/{r['fresh_runs']})" for r in eb["only_fresh"]) + ".",
          "Restart helps these tasks in hindsight. Choosing each point's action on two repeats and scoring it on the third "
          f"gains nothing over always-continue overall ({m['oracle_cross_fit']:.3f}; interval above), or "
          f"{m['oracle_cross_fit_ties_continue'] - m['always_continue']:+.3f} when ties go to continue (no interval computed).", ""]
    (out / "REPORT.md").write_text("\n".join(L))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    res = run()
    write(res, a.out)
    print(f"wrote {a.out}/REPORT.md")


if __name__ == "__main__":
    main()
