"""Nov 25 deliverable: fit T and O, compare the POMDP with the baselines, figures.
AI-assisted (Claude); see policies/README.md. No model calls.

    python -m policies.report_nov25                       # writes results/nov25/
    python -m policies.report_nov25 --out DIR --lambdas 0 1 3 10 30 100

Writes results.json, REPORT.md (numbers only; interpretation is the team's, in the
handoff), and, if matplotlib is installed, fig_frontier.png, fig_actions.png and
fig_visible.png.
"""

from __future__ import annotations

import argparse
import glob
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from .pomdp import ABLATIONS, HIDDEN, MAIN_FEATURES, STATUSES, fit, load_episodes, obs_space, run_all

REPO = Path(__file__).resolve().parents[1]
RUNS = REPO / "runs" / "stage2-issues"
SUPPLEMENTS = REPO / "runs" / "stage2-restart-full"
TITLE = "Nov 25"                 # report heading; main() sets these from the command line
DATA = "24 dev tasks"
NOTES = "docs/HANDOFF_NOV25.md"
ACTION_ORDER = ("continue", "reset_context", "rollback", "restart", "restart_full", "stop")


def visible_check(run_dirs, supplements=SUPPLEMENTS) -> dict:
    """Held-out success of every graded end state by visible result, per task.
    Rollback rows that reuse restart's samples are counted once."""
    per = defaultdict(Counter)
    for rd in run_dirs:
        for sub in [rd] + (sorted(Path(supplements).glob("*")) if supplements else []):
            f = Path(sub) / "outcomes.jsonl"
            if not f.exists():
                continue
            man = json.loads((Path(sub) / "manifest.json").read_text())
            if sub != rd and Path(man.get("checkpoints_from") or "").name != Path(rd).name:
                continue
            for line in f.read_text().splitlines():
                r = json.loads(line)
                if r.get("reused_from", "").startswith("restart repeat"):
                    continue
                vis = r.get("visible") or {}
                passed = (vis.get("counts") or {}).get("passed", -1)
                cls = "pass" if vis.get("all_passed") else ("none" if passed == 0 else "fail")
                ok = bool(r["heldout"]["all_passed_fixed"])
                per[man["task_id"]][(cls, ok)] += 1
    return {t: {f"{c}_{'ok' if ok else 'bad'}": n for (c, ok), n in sorted(cnt.items())} for t, cnt in per.items()}


def _rate(ok, n):
    return f"{ok}/{n} ({ok / n:.0%})" if n else "-"


def action_table(episodes) -> dict:
    """Mean held-out success by decision-point type and action (per task, then mean)."""
    out = defaultdict(lambda: defaultdict(list))
    for ep in episodes:
        for i, cp in enumerate(ep.checkpoints):
            kind = cp["label"] if cp.get("kind") == "fixed" else "early"
            for a in ACTION_ORDER:
                reps = ep.outcomes.get((cp["label"], a))
                if reps and not (a == "rollback" and i == 0):
                    out[kind][a].append(mean(o.success_fixed for o in reps))
    return {k: {a: (mean(v), len(v)) for a, v in d.items()} for k, d in out.items()}


def figures(res, actions_tab, vis, out: Path) -> list[str]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    ink, muted, grid = "#0b0b0b", "#52514e", "#e4e3de"
    blue, orange, aqua = "#2a78d6", "#eb6834", "#1baf7a"
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": muted, "axes.labelcolor": ink,
                         "xtick.color": muted, "ytick.color": muted, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.grid": True, "grid.color": grid,
                         "grid.linewidth": 0.6})
    made = []

    # 1. success vs cost: baselines (fixed points) and the POMDP traced over lambda
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    groups = defaultdict(list)   # baselines at (almost) the same point share one label
    for name, r in res["baselines"].items():
        s = r["summary"]
        groups[(round(s["cost_usd"] * 1000, 1), round(s["success_fixed"], 3))].append(name.replace("reference:", "ref:"))
    for (x, y), names in groups.items():
        ax.scatter(x, y, s=22, color=muted, zorder=3)
        left = "stop-on-submit-and-visible-pass" in names   # sits just left of always-continue
        ax.annotate(" = ".join(names), (x, y), textcoords="offset points",
                    xytext=(-5 if left else 5, -9 if "fixed-stop" in names else 3),
                    ha="right" if left else "left", fontsize=6.5, color=muted)
    lams = res["lambdas"]
    for m, col, lab in (("exact", blue, "POMDP, exact (LOTO)"), ("qmdp", aqua, "POMDP, QMDP (LOTO)"),
                        ("oracle", orange, "oracle (sees held-out)")):
        xs = [res["pomdp"][str(l)][m]["summary"]["cost_usd"] * 1000 for l in lams]
        ys = [res["pomdp"][str(l)][m]["summary"]["success_fixed"] for l in lams]
        ax.plot(xs, ys, marker="o", color=col, lw=2, ms=4, label=lab, zorder=4,
                ls="--" if m == "oracle" else "-")
    ax.set_xlabel("mean cost per episode (USD x 1000)")
    ax.set_ylabel("held-out success")
    ax.set_title(f"Success vs. cost, {DATA} (POMDP points: lambda = {', '.join(f'{l:g}' for l in lams)})",
                 fontsize=9, color=ink, loc="left")
    ax.legend(frameon=False, fontsize=7.5, loc="lower left", bbox_to_anchor=(0.3, 0.12))
    fig.tight_layout()
    fig.savefig(out / "fig_frontier.png", dpi=200)
    plt.close(fig)
    made.append("fig_frontier.png")

    # 2. success by decision point and action
    kinds = [k for k in ("cp10", "cp20", "early") if k in actions_tab]
    acts = [a for a in ACTION_ORDER if any(a in actions_tab[k] for k in kinds)]
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    width = 0.8 / len(kinds)
    cols = [blue, orange, aqua]
    for j, k in enumerate(kinds):
        xs = [i + (j - (len(kinds) - 1) / 2) * width for i in range(len(acts))]
        ys = [actions_tab[k].get(a, (0, 0))[0] for a in acts]
        n = max(v[1] for v in actions_tab[k].values())
        ax.bar(xs, ys, width * 0.92, color=cols[j], label=f"{k} ({n} tasks)", zorder=3)
    ax.set_xticks(range(len(acts)), acts)
    ax.set_ylabel("mean held-out success")
    ax.set_ylim(0, 1)
    ax.grid(axis="x", visible=False)
    ax.set_title("Success by decision point and action (rollback at the first point = restart, omitted)",
                 fontsize=9, color=ink, loc="left")
    ax.legend(frameon=False, fontsize=7.5, ncol=3, loc="upper right")
    fig.tight_layout()
    fig.savefig(out / "fig_actions.png", dpi=200)
    plt.close(fig)
    made.append("fig_actions.png")

    # 3. visible vs held-out per task
    tasks = sorted(vis, key=lambda t: t.lower())
    fig, ax = plt.subplots(figsize=(6.4, 5.2))
    for cls, col, mk in (("pass", blue, "o"), ("fail", orange, "s"), ("none", aqua, "D")):
        ys, xs, ss = [], [], []
        for i, t in enumerate(tasks):
            ok, bad = vis[t].get(f"{cls}_ok", 0), vis[t].get(f"{cls}_bad", 0)
            if ok + bad:
                ys.append(i)
                xs.append(ok / (ok + bad))
                ss.append(10 + 3 * (ok + bad))
        label = {"pass": "visible pass", "fail": "visible fail", "none": "visible: nothing passed (not run)"}[cls]
        ax.scatter(xs, ys, s=ss, color=col, marker=mk, label=label, zorder=3, edgecolors="white", linewidths=0.8)
    ax.set_yticks(range(len(tasks)), [t.split("__")[-1][:28] for t in tasks], fontsize=6.5)
    ax.set_xlabel("held-out success rate (marker area = number of graded end states)")
    ax.set_xlim(-0.05, 1.05)
    ax.set_title("Visible vs. held-out tests, per task", fontsize=9, color=ink, loc="left")
    ax.legend(frameon=False, fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.09), ncol=3)
    fig.tight_layout()
    fig.savefig(out / "fig_visible.png", dpi=200)
    plt.close(fig)
    made.append("fig_visible.png")
    return made


def write_report(res, model, vis, actions_tab, figs, out: Path) -> None:
    L = [str(l) for l in res["lambdas"]]
    n = len(next(iter(res["baselines"].values()))["per_task"])
    lines = [f"# {TITLE}: fitted POMDP vs. baselines ({DATA})", "",
             "Generated by `python -m policies.report_nov25`. Numbers only; interpretation is in "
             f"`{NOTES}`. AI-generated tables (Claude). No model calls.", "",
             f"Actions: {', '.join(res['actions'])}. Main observation: ({', '.join(MAIN_FEATURES)}). "
             f"POMDP rows are leave-one-task-out: the model is fitted on the other {n - 1} tasks.", ""]

    lines += [f"## Labels (fit on all {n} tasks)", "",
              "q is S if stopping passes, else the status of the best action (ties: least intervention; "
              "nothing works = X). d is hard if any decision point of the task is not S.", "",
              "| h | first decision point | later decision point |", "|---|---:|---:|"]
    cnt = Counter((h, first) for _, first, _, h in model.labels)
    for h in HIDDEN:
        if cnt[(h, True)] or cnt[(h, False)]:
            lines.append(f"| {h[0]}, {h[1]} | {cnt[(h, True)]} | {cnt[(h, False)]} |")
    lines += ["", "Points that are not S:", ""]
    for t, first, o, h in model.labels:
        if h[1] != "S":
            lines.append(f"- {t}: {'first' if first else 'later'} point, obs {o}, q = {h[1]}")

    obs = obs_space(model.features)
    lines += ["", "## Observation model O(o | h), o = (submitted, visible pass; no_tests = the task has no visible tests)", "",
              "| h | " + " | ".join(str(o) for o in obs) + " |", "|---|" + "---:|" * len(obs)]
    for h in HIDDEN:
        lines.append(f"| {h[0]}, {h[1]} | " + " | ".join(f"{model.O[h][o]:.2f}" for o in obs) + " |")
    lines += ["", "## Transition model T(q' | h, continue) (d does not change)", "",
              "| h | " + " | ".join(STATUSES) + " |", "|---|" + "---:|" * 4]
    for h in HIDDEN:
        lines.append(f"| {h[0]}, {h[1]} | " + " | ".join(f"{model.T[h][(h[0], q)]:.2f}" for q in STATUSES) + " |")
    acts = [a for a in ACTION_ORDER if a in model.actions]
    lines += ["", "## Success model P(held-out pass | h, a)", "",
              "| h | " + " | ".join(acts) + " |", "|---|" + "---:|" * len(acts)]
    for h in HIDDEN:
        lines.append(f"| {h[0]}, {h[1]} | " + " | ".join(f"{model.success[h][a]:.2f}" for a in acts) + " |")
    lines += ["", "Prior at the first decision point: " +
              ", ".join(f"{h[0]}/{h[1]} {p:.2f}" for h, p in model.prior.items()) + ".", "",
              "Mean branch cost (USD, first / later point): " +
              ", ".join(f"{a} {model.cost[(a, True)]:.4f} / {model.cost[(a, False)]:.4f}" for a in acts) +
              f"; base segment to the next point {model.segment_cost:.4f}.", ""]

    lines += ["## Visible vs. held-out tests, per task", "",
              "Held-out success among all graded end states (base + branches), by the visible result there. "
              "'none' = no visible test passed (the tests did not run or errored).", "",
              "| Task | visible pass | visible fail | none passed |", "|---|---:|---:|---:|"]
    tot = Counter()
    for t in sorted(vis):
        v = vis[t]
        cells = []
        for c in ("pass", "fail", "none"):
            ok, bad = v.get(f"{c}_ok", 0), v.get(f"{c}_bad", 0)
            tot[f"{c}_ok"] += ok
            tot[f"{c}_bad"] += bad
            cells.append(_rate(ok, ok + bad))
        lines.append(f"| {t} | " + " | ".join(cells) + " |")
    lines.append("| **all** | " + " | ".join(_rate(tot[f"{c}_ok"], tot[f"{c}_ok"] + tot[f"{c}_bad"])
                                           for c in ("pass", "fail", "none")) + " |")
    mixed = [t for t in vis if sum(vis[t].get(f"pass_{k}", 0) for k in ("ok", "bad"))
             and sum(vis[t].get(f"fail_{k}", 0) for k in ("ok", "bad"))]
    mo = {c: (sum(vis[t].get(f"{c}_ok", 0) for t in mixed),
              sum(vis[t].get(f"{c}_ok", 0) + vis[t].get(f"{c}_bad", 0) for t in mixed)) for c in ("pass", "fail")}
    lines += ["", f"Within the {len(mixed)} tasks that have both visible passes and visible fails: "
              f"pass {_rate(*mo['pass'])}, fail {_rate(*mo['fail'])}.", ""]

    lines += ["## Success by decision point and action", "", "| Decision point | " + " | ".join(ACTION_ORDER) + " |",
              "|---|" + "---:|" * len(ACTION_ORDER)]
    for k in ("cp10", "cp20", "early"):
        if k in actions_tab:
            lines.append(f"| {k} | " + " | ".join(f"{actions_tab[k][a][0]:.2f}" if a in actions_tab[k] else "-"
                                              for a in ACTION_ORDER) + " |")

    lines += ["", "## POMDP vs. baselines", "",
              "Reward = success - lambda * cost (USD per episode). Intervals: 95% bootstrap over tasks. "
              "'diff vs best baseline' is the paired 95% interval of the reward difference against the best "
              "baseline at that lambda (picked in hindsight, which favours the baseline).", ""]
    for l in L:
        lam = float(l)
        rows = []
        for n, r in res["baselines"].items():
            rows.append((n, r["summary"], r["ci"][l], None))
        for m in ("exact", "qmdp", "oracle"):
            r = res["pomdp"][l][m]
            rows.append((f"**pomdp-{m}**" if m != "oracle" else "oracle (upper bound)", r["summary"], r["ci"],
                         r["vs_best_baseline"]))
        rows.sort(key=lambda x: -x[1]["reward"][l])
        lines += [f"### lambda = {lam:g}", "",
                  "| Policy | Reward | Success [95%] | Cost $ | Tokens | False acc. | diff vs best baseline |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for n, s, ci, vs in rows:
            d = f"[{vs['reward_diff_ci'][0]:+.3f}, {vs['reward_diff_ci'][1]:+.3f}]" if vs else ""
            lines.append(f"| {n} | {s['reward'][l]:.3f} | {s['success_fixed']:.3f} [{ci['success_fixed'][0]:.2f}, "
                         f"{ci['success_fixed'][1]:.2f}] | {s['cost_usd']:.4f} | {s['tokens']:,.0f} | "
                         f"{s['false_acceptance']:.3f} | {d} |")
        ch = res["pomdp"][l]["exact"]["choices"]
        agg = Counter()
        for k, v in ch.items():
            a, dp = k.split("@", 1)
            agg[f"{a}@{dp if dp in ('cp10', 'cp20') else 'early'}"] += v
        lines += ["", "pomdp-exact choices: " + ", ".join(f"{k} {v}" for k, v in sorted(agg.items())), ""]

    lines += ["## Observation ablation (pomdp-exact, leave-one-task-out): reward", "",
              "| Observations | " + " | ".join(f"lambda {float(l):g}" for l in L) + " |", "|---|" + "---:|" * len(L)]
    for name in ABLATIONS:
        lines.append(f"| {name} | " + " | ".join(f"{res['ablation'][l][name]['summary']['reward'][l]:.3f}"
                                               for l in L) + " |")
    lines += ["", "## Figures", ""] + [f"![{f}]({f})" for f in figs]
    (out / "REPORT.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    global TITLE, DATA, NOTES
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=REPO / "results" / "nov25")
    ap.add_argument("--lambdas", nargs="*", type=float, default=[0.0, 1.0, 3.0, 10.0, 30.0, 100.0])
    ap.add_argument("--runs", default=str(RUNS / "stage2-issues-*"), help="glob of run directories")
    ap.add_argument("--supplements", default=str(SUPPLEMENTS), help="extra-arm runs ('' for none)")
    ap.add_argument("--title", default=TITLE)
    ap.add_argument("--data", default=DATA, help="dataset description for headings")
    ap.add_argument("--notes", default=NOTES, help="where the interpretation lives")
    args = ap.parse_args()
    TITLE, DATA, NOTES = args.title, args.data, args.notes
    runs = [Path(p) for p in sorted(glob.glob(args.runs))
            if ".partial-" not in p and (Path(p) / "summary.json").exists()]
    supplements = Path(args.supplements) if args.supplements else None
    episodes, actions = load_episodes(runs, supplements)
    res = run_all(episodes, actions, args.lambdas)
    model = fit(episodes, actions)
    vis = visible_check(runs, supplements)
    tab = action_table(episodes)
    args.out.mkdir(parents=True, exist_ok=True)
    res["visible_check"] = vis
    (args.out / "results.json").write_text(json.dumps(res, indent=1, default=str))
    figs = figures(res, tab, vis, args.out)
    write_report(res, model, vis, tab, figs, args.out)
    print(f"wrote {args.out}/REPORT.md, results.json" + (f", {', '.join(figs)}" if figs else " (no matplotlib: no figures)"))


if __name__ == "__main__":
    main()
