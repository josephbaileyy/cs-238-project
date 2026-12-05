"""Final-report figures from the committed results.json files. No model calls, no run data.
AI-generated (Claude).

    ~/.cache/cs238/venvs/harness/bin/python docs/final_report/make_figures.py

Writes the three figures final_report.tex includes, docs/final_report/figures/
{state_action,frontier,headroom}_simple.pdf, sized to print at the widths final_report.tex gives them
(\fignarrow, \figfull, \figapp; frontier = two panels side by side at full text width). Reads:
  results/headroom/results.json                 fig. headroom (five datasets)
  results/deepswe/analysis/results.json         fig. headroom (DeepSWE row; same code, `python -m policies.deepswe`)
  results/cost_frontier/results.json            fig. frontier
  results/structure/results.json                fig. state_action (equal step budget; policies/structure.py)
Each figure's numbers are printed to stdout so they can be checked against FACTS.md. After saving, a
check fails loudly if any text would print below MIN_PT at its width in the paper.
Dec 4: the *_simple figures (first made outside this script, commit 9c37f0f) are now made here.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.text  # noqa: E402
import matplotlib.ticker  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "figures"
TEXTWIDTH = 5.5   # in, neurips_2026.sty
# Print widths come from the \figfull / \fignarrow / \figapp macros in final_report.tex, so the
# legibility check below always uses the widths the paper actually prints at.
_TEX = (Path(__file__).resolve().parent / "final_report.tex").read_text()
def _macro(m: str, default: float | None = None) -> float:
    hit = re.search(r"\\newcommand\{\\%s\}\{([\d.]+)\\linewidth\}" % m, _TEX)
    if hit is None and default is None:
        raise SystemExit(f"final_report.tex has no \\{m} macro")
    return float(hit.group(1)) if hit else default


PRINT_IN = {"state_action_simple": _macro("fignarrow") * TEXTWIDTH,
            "frontier_simple": _macro("figfull", 1.0) * TEXTWIDTH,   # side-by-side panels, full text width
            "headroom_simple": _macro("figapp") * TEXTWIDTH}
MIN_PT = 7.0

# Palette: dataviz reference instance, categorical slots 1-3 (validated all-pairs, light),
# text inks, recessive grid; sequential blue ramp for the heatmap.
INK, INK2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
BLUE, ORANGE, AQUA, GRAY = "#257de0", "#f47230", "#00b894", "#8c8c8c"
SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]

NAMES = {"nov25-dev": "SWE-rebench dev", "nov25-heldout": "SWE-rebench held-out",
         "swepro-hard": "SWE-bench Pro dev, 4k", "swepro-hard2": "SWE-bench Pro dev, 32k",
         "swepro-heldout": "SWE-bench Pro held-out", "deepswe": "DeepSWE"}

plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
    "font.size": 7.5, "axes.titlesize": 7.5, "axes.labelsize": 7.5, "xtick.labelsize": 7, "ytick.labelsize": 7,
    "legend.fontsize": 7, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
    "ytick.color": INK2, "text.color": INK, "axes.spines.top": False, "axes.spines.right": False,
    "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "pdf.fonttype": 42, "ps.fonttype": 42, "savefig.dpi": 300, "figure.facecolor": SURFACE,
})


def load(rel: str) -> dict:
    return json.loads((REPO / rel).read_text())


def save(fig, name: str) -> list[Path]:
    """Save the PDF, then fail if any text would print below MIN_PT once scaled to its width in the paper."""
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / f"{name}.pdf"
    sizes = [t.get_fontsize() for t in fig.findobj(matplotlib.text.Text) if t.get_visible() and t.get_text().strip()]
    for leg in fig.legends + [a.get_legend() for a in fig.axes if a.get_legend()]:
        sizes += [t.get_fontsize() for t in leg.get_texts()]
    fig.savefig(p, facecolor=SURFACE, bbox_inches="tight", pad_inches=0.02, metadata={"CreationDate": None})
    plt.close(fig)
    box = re.search(rb"/MediaBox \[\s*0 0 ([\d.]+) ([\d.]+)\s*\]", p.read_bytes())
    w_in, h_in = float(box.group(1)) / 72, float(box.group(2)) / 72
    scale = PRINT_IN[name] / w_in
    smallest = min(sizes) * scale
    print(f"  {name}: {w_in:.2f} x {h_in:.2f} in, printed at {PRINT_IN[name]:.2f} in (x{scale:.2f}); "
          f"smallest text {smallest:.1f} pt")
    if smallest < MIN_PT - 0.05:
        raise SystemExit(f"{name}: smallest text prints at {smallest:.1f} pt < {MIN_PT} pt")
    return [p]


def grid(ax, axis="both"):
    ax.grid(axis=axis, color=GRID, lw=0.6)
    ax.set_axisbelow(True)


# --- a. headroom ---------------------------------------------------------------------------

def fig_headroom() -> list[Path]:
    H = load("results/headroom/results.json")["headroom"]
    D = load("results/deepswe/analysis/results.json")
    rows = []   # (name, tasks, always-continue, {key: (diff, lo, hi)})
    for n in ("nov25-dev", "nov25-heldout", "swepro-hard", "swepro-hard2", "swepro-heldout"):
        h = H[n]
        m, ci = h["means"], h["ci_vs_continue"]
        rows.append((n, h["tasks"], m["always_continue"],
                     {k: (m[k] - m["always_continue"], *ci[k]) for k in ("oracle_in_sample", "oracle_cross_fit")}))
    b = D["bound"]["0.0"]   # same policies/headroom code; best baseline at lambda 0 is always-continue
    assert b["best_baseline"] == "always-continue" and abs(b["AC"] - D["headroom"]["always_continue"]) < 1e-12
    rows.append(("deepswe", D["tasks"], b["AC"],
                 {"oracle_in_sample": (b["in_sample_minus_B"]["value"], *b["in_sample_minus_B"]["ci"]),
                  "oracle_cross_fit": (b["cross_fit_minus_B"]["value"], *b["cross_fit_minus_B"]["ci"])}))

    fig, ax = plt.subplots(figsize=(3.3, 1.95), layout="constrained")
    series = (("oracle_in_sample", "in-sample oracle", ORANGE, "o", -0.17, False),
              ("oracle_cross_fit", "cross-fit oracle", BLUE, "D", 0.17, True))
    ys = [0, 1, 2, 3, 4, 5.45]          # DeepSWE set apart (different agent budget, kept apart in the paper)
    print("headroom: dataset, tasks, always-continue, [key diff [ci]]")
    for (n, tasks, ac, d), y in zip(rows, ys):
        row = [n, str(tasks), f"{ac:.3f}"]
        for key, _, col, mk, dy, filled in series:
            v, lo, hi = d[key]
            ax.plot([lo, hi], [y + dy] * 2, color=col, lw=1.3, solid_capstyle="butt", zorder=2)
            ax.plot(v, y + dy, mk, color=col, ms=4.2, mfc=col if filled else SURFACE, mec=col, mew=1.1, zorder=3)
            row.append(f"{key} {v:+.3f} [{lo:+.3f}, {hi:+.3f}]")
        print("  " + "; ".join(row))
    ax.axhline(4.72, color=GRID, lw=0.8)
    ax.axvline(0, color=INK, lw=0.8, zorder=1)
    ax.set_yticks(ys)
    ax.set_yticklabels([NAMES[r[0]] for r in rows], color=INK)
    ax.set_ylim(ys[-1] + 0.5, -0.5)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("success gain over always-continue, λ = 0")
    ax.set_xlim(-0.15, 0.4)
    ax.xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(0.1))
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: "0" if abs(x) < 1e-9 else f"{x:+.1f}"))
    grid(ax, "x")
    ax.spines["left"].set_visible(False)
    handles = [Line2D([], [], color=c, marker=mk, ms=4.2, mfc=c if f else SURFACE, mec=c, mew=1.1, lw=1.3, label=lab)
               for _, lab, c, mk, _, f in series]
    ax.legend(handles=handles, loc="lower left", bbox_to_anchor=(-0.02, 1.0), ncol=2, frameon=False,
              handlelength=1.5, handletextpad=0.4, columnspacing=1.0, borderaxespad=0.2)
    return save(fig, "headroom_simple")


# --- b. cost-success frontier -----------------------------------------------------------------

# (key, label, color, marker, filled, zorder): the three that sit together at the right are
# drawn hollow with distinct shapes so coinciding points stay visible (accept-submit on top).
BASELINES = (("always-continue", "always-continue", INK, "o", True, 5),
             ("accept-submit", "agent's own stop", INK, "^", False, 7),
             ("stop-on-submit-and-visible-pass", "stop at submit if visible tests pass", GRAY, "s", False, 6),
             ("fixed-stop", "stop at first decision point", GRAY, "v", True, 5))
# (baseline, label, text offset in points, alignment, leader start on the text box) for the leader labels on
# the Pro 32k panel: each leader runs from the end of its label nearly straight to its own marker
LEADERS = (("accept-submit", "agent's own stop", (-50, 13), "right", (0.6, 0)),
           ("always-continue", "always-continue", (5, 13), "right", (0.97, 0)),
           ("stop-on-submit-and-visible-pass", "stop at submit if\nvisible tests pass", (5, -30), "right", (0.97, 1)))
POMDPS = (("progress-exact", "progress POMDP", AQUA, "o", 1.5, "-", 3.6),
          ("pomdp-exact", "status POMDP (labels from outcomes)", ORANGE, "D", 0.9, (0, (3, 1.6)), 2.8))


def _mark(color, filled):
    return {"color": color, "mfc": color if filled else "none", "mec": SURFACE if filled else color,
            "mew": 0.8 if filled else 1.0}


def fig_frontier() -> list[Path]:
    R = load("results/cost_frontier/results.json")
    sets = ("swepro-hard2", "nov25-dev")
    fig, axes = plt.subplots(1, 2, figsize=(5.5, 2.45), sharey=True)
    lams = None
    for ax, n in zip(axes, sets):
        r = R[n]
        fr = r["oracle_frontier"]
        ax.plot([p["cost_usd"] for p in fr], [p["success"] for p in fr], color=BLUE, lw=1.5, marker="o", ms=2.6,
                zorder=3, solid_joinstyle="round")
        print(f"frontier {n}: oracle frontier {len(fr)} points, success {fr[0]['success']:.3f}..{fr[-1]['success']:.3f}")
        for key, _, col, mk, lw, ls, ms in POMDPS:
            d = r["fitted"][key]
            lams = list(d)
            ax.plot([d[L]["cost_usd"] for L in d], [d[L]["success_fixed"] for L in d], color=col, lw=lw, ls=ls,
                    marker=mk, ms=ms, mec=SURFACE, mew=0.6, zorder=4 if key == "progress-exact" else 3.5)
            print(f"  {key}: " + ", ".join(f"lam {float(L):g} {d[L]['success_fixed']:.3f} ${d[L]['cost_usd']:.4f}"
                                           for L in d))
        for key, lab, col, mk, filled, z in BASELINES:
            b = r["baselines"][key]
            ax.plot(b["cost_usd"], b["success_fixed"], mk, ms=5.5, zorder=z, **_mark(col, filled))
            print(f"  {key}: success {b['success_fixed']:.3f}, ${b['cost_usd']:.4f}")
        if n == "swepro-hard2":   # these three sit within $0.0012 at the same success: label them with leaders
            for key, text, off, ha, rel in LEADERS:
                b = r["baselines"][key]
                ax.annotate(text, (b["cost_usd"], b["success_fixed"]), xytext=off, textcoords="offset points",
                            ha=ha, va="center", fontsize=7, color=INK, linespacing=1.0, zorder=8,
                            arrowprops={"arrowstyle": "-", "color": INK2, "lw": 0.5, "shrinkA": 1, "shrinkB": 3.5,
                                        "relpos": rel})
        ax.set_title(f"{NAMES[n]} ({r['tasks']} tasks)", loc="left", color=INK, pad=5)
        ax.set_ylim(0.5, 1.0)
        ax.yaxis.set_major_locator(matplotlib.ticker.MultipleLocator(0.1))
        ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(nbins=5, steps=[1, 2, 5, 10]))
        ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:g}"))
        ax.set_xlabel("cost per task (USD)", labelpad=2)
        grid(ax)
    lam_txt = ", ".join(f"{float(L):g}" for L in lams)
    handles = [Line2D([], [], color=BLUE, lw=1.5, marker="o", ms=2.6, label="oracle (sees hidden tests)")]
    handles += [Line2D([], [], color=c, lw=lw, ls=ls, marker=mk, ms=ms, mec=SURFACE, mew=0.6, label=lab)
                for _, lab, c, mk, lw, ls, ms in POMDPS]
    handles += [Line2D([], [], marker=mk, ls="", ms=5.5, label=lab, **_mark(c, f)) for _, lab, c, mk, f, _ in BASELINES]
    axes[0].set_ylabel("success rate (hidden tests)")
    axes[1].tick_params(axis="y", labelleft=False)
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.0), ncol=3,
               frameon=False, handlelength=1.6, handletextpad=0.4, columnspacing=1.2, labelspacing=0.35)
    fig.tight_layout(rect=(0, 0.47 / 2.45, 1, 1), w_pad=1.2)   # bottom 0.47 in: the three legend rows
    print(f"  POMDPs traced over lambda = {lam_txt} (leave-one-task-out)")
    return save(fig, "frontier_simple")


# --- c. success by progress state and action, at equal step budget ---------------------------

# Nov 30: columns are grouped by step budget (policies/structure.py): 10-step branches; the rest of
# the run, where both arms run to step 30 (always-continue from the point vs. restart_full, only at
# points whose base run reached step 20); stop. Dec 4: cells with n < MIN_N are hatched grey, show only
# n (no rate) and are never outlined; cells with no points are blank with a dashed border. Each group
# header names the points its columns use; the counts are computed from the data and checked below.
GROUPS = (("10 more steps", (("continue", "continue"), ("reset_context", "reset"),
                             ("rollback", "rollback"), ("restart", "restart"))),
          ("to step 30", (("continue_to_end_eq", "continue"), ("restart_full_eq", "restart\n(full)"))),
          ("0 steps", (("stop", "stop"),)))
STATES = ("done", "partial", "none", "broken")
GAP = 0.35
MIN_N = 5
PALE = "#f0f0f0"


def fig_state_action() -> list[Path]:
    R = load("results/structure/results.json")
    F = R["figure"]
    cmap = LinearSegmentedColormap.from_list("seq", SEQ)
    pts = R["points"]["swepro-hard2"]
    tot = lambda k: sum(F[s][k]["n"] for s in STATES)   # noqa: E731
    total, eq = pts["points"], pts["equal_horizon"]
    first = pts["tasks"]                                  # one first decision point per task (one base run each)
    # every 10-step arm and stop use all points; rollback only after the first point; the to-step-30 pair
    # only the equal-horizon points (base run reached step 20)
    assert sum(pts["states"].values()) == total
    assert all(tot(k) == total for k in ("continue", "reset_context", "restart", "stop")), "10-step/stop counts"
    assert tot("rollback") == total - first, "rollback should exist at every non-first point"
    assert tot("continue_to_end_eq") == tot("restart_full_eq") == eq == R["preservation"]["swepro-hard2"]["all"]["rest_equal"]["n"]
    subsets = {"10 more steps": f"all {total} points\n(rollback: {tot('rollback')}, not at first)",
               "to step 30": f"{eq} points on runs\nreaching step 20",
               "0 steps": f"all {total}"}
    print(f"  headers: " + " | ".join(f"{g}: {t!r}" for g, t in subsets.items()))
    cw, rh, top, bot = 0.335, 0.40, 0.82, 0.32      # cell width / row height, room above and below (in)
    ncols = sum(len(c) for _, c in GROUPS) + GAP * (len(GROUPS) - 1)
    W, H = 0.45 + ncols * cw + 0.05, top + len(STATES) * rh + bot
    fig = plt.figure(figsize=(W, H))
    ax = fig.add_axes((0.45 / W, bot / H, ncols * cw / W, len(STATES) * rh / H))
    xs, x = [], 0.0
    for gi, (_, cols) in enumerate(GROUPS):
        xs.append([x + j for j in range(len(cols))])
        x += len(cols) + GAP
    print(f"state_action swepro-hard2 (equal budget): state, group, cells; best among n >= {MIN_N}")
    for i, s in enumerate(STATES):
        for (gname, cols), gx in zip(GROUPS, xs):
            vals = {k: F[s][k]["mean"] for k, _ in cols if F[s][k]["n"] > 0 and F[s][k]["mean"] is not None}
            solid = {k: v for k, v in vals.items() if F[s][k]["n"] >= MIN_N}
            top = max(solid.values()) if solid else None
            best = [k for k, v in solid.items() if len(cols) > 1 and abs(v - top) < 1e-9]
            print(f"  {s} | {gname}: " + ", ".join(
                f"{k} {F[s][k]['mean']:.3f} (n={F[s][k]['n']})" if k in vals else f"{k} no data" for k, _ in cols)
                + f"; best {best}")
            for (k, _), xj in zip(cols, gx):
                c = F[s][k]
                if k not in vals:      # no decision points: blank, dashed border
                    ax.add_patch(plt.Rectangle((xj - 0.44, i - 0.44), 0.88, 0.88, fc=SURFACE, ec=GRAY, lw=0.6,
                                               ls=(0, (2, 1.5))))
                    ax.text(xj, i, "no\ndata", ha="center", va="center", fontsize=7, color=INK2, linespacing=0.95)
                    continue
                v, nn = float(c["mean"]), c["n"]
                if nn < MIN_N:         # too few points: neutral hatched fill, grey text, never outlined
                    ax.add_patch(plt.Rectangle((xj - 0.5, i - 0.5), 1, 1, fc=PALE, ec="#c4c4c4", lw=0, hatch="//////"))
                    ax.add_patch(plt.Rectangle((xj - 0.5, i - 0.5), 1, 1, fc="none", ec=SURFACE, lw=1.5))
                    txt, ntxt, w = INK2, INK2, "normal"
                else:
                    ax.add_patch(plt.Rectangle((xj - 0.5, i - 0.5), 1, 1, fc=cmap(v), ec=SURFACE, lw=1.5))  # float: cmap(int) indexes the LUT
                    txt = SURFACE if v > 0.55 else INK
                    ntxt, w = txt, "bold" if k in best else "normal"
                if nn < MIN_N:         # rate not shown: n only
                    ax.text(xj, i, f"n={nn}", ha="center", va="center", fontsize=7, color=ntxt,
                            bbox={"fc": PALE, "ec": "none", "pad": 0.6})
                else:
                    ax.text(xj, i - 0.14, f"{v:.2f}", ha="center", va="center", fontsize=7.5, color=txt, fontweight=w)
                    ax.text(xj, i + 0.24, f"n={nn}", ha="center", va="center", fontsize=7, color=ntxt)
                if k in best:
                    ax.add_patch(plt.Rectangle((xj - 0.43, i - 0.43), 0.86, 0.86, fc="none", ec=ORANGE, lw=1.4))
    allx = [xj for gx in xs for xj in gx]
    ax.set_xlim(-0.5, allx[-1] + 0.5)
    ax.set_ylim(len(STATES) - 0.5, -0.5)
    ax.set_xticks([])
    for (gname, cols), gx in zip(GROUPS, xs):     # column labels, then the budget-group header above them
        for (_, lab), xj in zip(cols, gx):
            ax.text(xj, -0.56, lab, ha="center", va="bottom", fontsize=7, color=INK, linespacing=0.95)
        cx = (gx[0] + gx[-1]) / 2   # bold budget title, then the points its columns use, then a rule
        ax.plot([gx[0] - 0.45, gx[-1] + 0.45], [-1.22, -1.22], color=INK2, lw=0.6, clip_on=False)
        ax.text(cx, -1.83, gname, ha="center", va="bottom", fontsize=7.5, color=INK, fontweight="bold")
        ax.text(cx, -1.80, subsets[gname], ha="center", va="top", fontsize=7, color=INK2, linespacing=1.0)
    ax.set_yticks(range(len(STATES)))
    ax.set_yticklabels(STATES, color=INK)
    ax.tick_params(length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    handles = [Patch(fc=PALE, ec="#c4c4c4", hatch="//////", lw=0, label=f"n < {MIN_N}, rate not shown"),
               Patch(fc=SURFACE, ec=ORANGE, lw=1.4, label=f"best in group, n ≥ {MIN_N}")]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.47, 0.0), ncol=2, frameon=False,
              handlelength=1.3, handleheight=1.0, handletextpad=0.4, columnspacing=1.0, borderaxespad=0.3)
    return save(fig, "state_action_simple")


def main() -> None:
    for f in (fig_state_action, fig_frontier, fig_headroom):
        for p in f():
            print("wrote", p.relative_to(REPO))


if __name__ == "__main__":
    main()
