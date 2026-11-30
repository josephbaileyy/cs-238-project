"""Final-report figures from the committed results.json files. No model calls, no run data.
AI-generated (Claude).

    ~/.cache/cs238/venvs/harness/bin/python docs/final_report/make_figures.py

Writes docs/final_report/figures/{headroom,frontier,state_action}.{pdf,png}, sized for one
column (3.3 in wide). Reads:
  results/headroom/results.json                 fig. headroom
  results/cost_frontier/results.json            fig. frontier
  results/structure/results.json                fig. state_action (equal step budget; policies/structure.py)
Each figure's numbers are printed to stdout so they can be checked against FACTS.md.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "figures"
WIDTH = 3.3   # inches, one column

# Palette: dataviz reference instance, categorical slots 1-3 (validated all-pairs, light),
# text inks, recessive grid; sequential blue ramp for the heatmap.
INK, INK2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
BLUE, ORANGE, AQUA, GRAY = "#257de0", "#f47230", "#00b894", "#8c8c8c"
SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]

NAMES = {"nov25-dev": "SWE-rebench dev", "nov25-heldout": "SWE-rebench held-out",
         "swepro-hard": "SWE-bench Pro dev, 4k", "swepro-hard2": "SWE-bench Pro dev, 32k",
         "swepro-heldout": "SWE-bench Pro held-out"}

plt.rcParams.update({
    "font.size": 7, "axes.titlesize": 7.5, "axes.labelsize": 7, "xtick.labelsize": 6.5, "ytick.labelsize": 6.5,
    "legend.fontsize": 6.5, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
    "ytick.color": INK2, "text.color": INK, "axes.spines.top": False, "axes.spines.right": False,
    "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "pdf.fonttype": 42, "ps.fonttype": 42, "savefig.dpi": 300, "figure.facecolor": SURFACE,
})


def load(rel: str) -> dict:
    return json.loads((REPO / rel).read_text())


def save(fig, name: str) -> list[Path]:
    OUT.mkdir(parents=True, exist_ok=True)
    paths = [OUT / f"{name}.pdf", OUT / f"{name}.png"]
    for p in paths:
        fig.savefig(p, facecolor=SURFACE, bbox_inches="tight", pad_inches=0.03,
                    metadata={"CreationDate": None} if p.suffix == ".pdf" else None)
    plt.close(fig)
    return paths


def grid(ax, axis="both"):
    ax.grid(axis=axis, color=GRID, lw=0.6)
    ax.set_axisbelow(True)


# --- a. headroom ---------------------------------------------------------------------------

def fig_headroom() -> list[Path]:
    H = load("results/headroom/results.json")["headroom"]
    order = list(NAMES)
    fig, ax = plt.subplots(figsize=(WIDTH, 2.35))
    series = (("oracle_in_sample", "in-sample oracle", BLUE, "o", -0.14),
              ("oracle_cross_fit", "cross-fit oracle", ORANGE, "D", 0.14))
    print("headroom: dataset, always-continue, [key diff [ci]]")
    for i, n in enumerate(order):
        h, y = H[n], len(order) - 1 - i
        m, ci = h["means"], h["ci_vs_continue"]
        row = [n, f"{m['always_continue']:.3f}"]
        for key, _, col, mk, dy in series:
            d = m[key] - m["always_continue"]
            lo, hi = ci[key]
            ax.plot([lo, hi], [y + dy] * 2, color=col, lw=1.4, solid_capstyle="round", zorder=2)
            ax.plot(d, y + dy, mk, color=col, ms=5, mec=SURFACE, mew=1.0, zorder=3)
            row.append(f"{key} {d:+.3f} [{lo:+.3f}, {hi:+.3f}]")
        print("  " + "; ".join(row))
    ax.axvline(0, color=INK, lw=0.8, zorder=1)
    ax.set_yticks(range(len(order)))
    ax.set_yticklabels([f"{NAMES[n]}\nn={H[n]['tasks']}, continue {H[n]['means']['always_continue']:.3f}"
                        for n in reversed(order)], fontsize=6.2)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("held-out success minus always-continue (95% paired bootstrap)")
    grid(ax, "x")
    ax.spines["left"].set_visible(False)
    handles = [Line2D([], [], color=c, marker=mk, ms=5, mec=SURFACE, lw=1.4, label=lab)
               for _, lab, c, mk, _ in series]
    handles.append(Line2D([], [], color=INK, lw=0.8, label="always-continue (0)"))
    ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.4, 1.0), ncol=3, frameon=False,
              handlelength=1.6, columnspacing=1.0)
    return save(fig, "headroom")


# --- b. cost-success frontier -----------------------------------------------------------------

# (key, label, color, marker, filled, zorder): the three that sit together at the right are
# drawn hollow with distinct shapes so coinciding points stay visible (accept-submit on top).
BASELINES = (("always-continue", "always-continue", INK, "o", True, 5),
             ("stop-on-submit-and-visible-pass", "stop on submit + visible pass", GRAY, "s", False, 6),
             ("accept-submit", "accept-submit (plain agent)", INK, "^", False, 7),
             ("fixed-stop", "stop at first decision point", GRAY, "v", True, 5))


def _mark(color, filled):
    return {"color": color, "mfc": color if filled else "none", "mec": SURFACE if filled else color,
            "mew": 1.0 if filled else 1.1}


def fig_frontier() -> list[Path]:
    R = load("results/cost_frontier/results.json")
    sets = ("swepro-hard2", "nov25-dev")
    fig, axes = plt.subplots(2, 1, figsize=(WIDTH, 4.3))
    lams = None
    for ax, n in zip(axes, sets):
        r = R[n]
        fr = r["oracle_frontier"]
        ax.plot([p["cost_usd"] for p in fr], [p["success"] for p in fr], color=BLUE, lw=1.6, marker="o", ms=2.5,
                zorder=3, solid_joinstyle="round")
        for key, col, mk in (("pomdp-exact", ORANGE, "D"), ("progress-exact", AQUA, "o")):
            d = r["fitted"][key]
            lams = list(d)
            ax.plot([d[L]["cost_usd"] for L in d], [d[L]["success_fixed"] for L in d], color=col, lw=1.2, marker=mk,
                    ms=4, mec=SURFACE, mew=0.8, zorder=4)
        print(f"frontier {n}:")
        for key, lab, col, mk, filled, z in BASELINES:
            b = r["baselines"][key]
            ax.plot(b["cost_usd"], b["success_fixed"], mk, ms=6.5 if not filled else 6, zorder=z, **_mark(col, filled))
            print(f"  {key}: success {b['success_fixed']:.3f}, ${b['cost_usd']:.4f}")
        ax.set_title(f"{NAMES[n]} ({r['tasks']} tasks)", loc="left", color=INK)
        ax.set_ylabel("held-out success")
        ax.set_ylim(0.5, 1.0)
        ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(nbins=5, steps=[1, 2, 5, 10]))
        ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:g}"))
        grid(ax)
    axes[-1].set_xlabel("mean cost per task (USD)")
    lam_txt = ", ".join(f"{float(L):g}" for L in lams)
    handles = [Line2D([], [], color=BLUE, lw=1.6, marker="o", ms=2.5, label="oracle frontier (uses held-out results)"),
               Line2D([], [], color=ORANGE, lw=1.2, marker="D", ms=4, mec=SURFACE, label="status-update POMDP (exact)"),
               Line2D([], [], color=AQUA, lw=1.2, marker="o", ms=4, mec=SURFACE, label="progress POMDP (exact)")]
    handles += [Line2D([], [], marker=mk, ls="", ms=6, label=lab, **_mark(c, f)) for _, lab, c, mk, f, _ in BASELINES]
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, -0.005), ncol=2, frameon=False,
               handlelength=1.8, columnspacing=1.0)
    fig.text(0.5, -0.035, f"POMDPs traced over lambda = {lam_txt} (leave-one-task-out)", ha="center",
             fontsize=6.2, color=INK2)
    fig.tight_layout(rect=(0, 0.15, 1, 1), h_pad=1.0)
    return save(fig, "frontier")


# --- c. success by progress state and action, at equal step budget ---------------------------

# Nov 30: the earlier version put the 10-step continue branch next to restart_full, which gets the
# rest of the step cap (20 steps at cp10). Columns are now grouped by budget (policies/structure.py):
# 10-step branches; the rest of the run where both arms may run to step 30 ("equal horizon":
# always-continue from the point vs. restart_full, only at points whose base run reached step 20); stop.
GROUPS = (("10 steps each", (("continue", "continue"), ("reset_context", "reset_\ncontext"),
                             ("rollback", "rollback"), ("restart", "restart"))),
          ("to step 30, both", (("continue_to_end_eq", "continue\nto end"), ("restart_full_eq", "restart_\nfull"))),
          ("0 steps", (("stop", "stop"),)))
STATES = ("done", "partial", "none", "broken")
GAP = 0.35


def fig_state_action() -> list[Path]:
    R = load("results/structure/results.json")
    F = R["figure"]
    cmap = LinearSegmentedColormap.from_list("seq", SEQ)
    fig, ax = plt.subplots(figsize=(WIDTH, 2.25))
    xs, x = [], 0.0
    for gi, (_, cols) in enumerate(GROUPS):
        xs.append([x + j for j in range(len(cols))])
        x += len(cols) + GAP
    print("state_action swepro-hard2 (equal budget): state, group, cells")
    for i, s in enumerate(STATES):
        for (gname, cols), gx in zip(GROUPS, xs):
            vals = {k: F[s][k]["mean"] for k, _ in cols if F[s][k]["n"] > 0 and F[s][k]["mean"] is not None}
            top = max(vals.values()) if vals else None
            best = [k for k, v in vals.items() if len(cols) > 1 and abs(v - top) < 1e-9]
            print(f"  {s} | {gname}: " + ", ".join(f"{k} {F[s][k]['mean']:.3f} (n={F[s][k]['n']})" if k in vals
                                                 else f"{k} no data" for k, _ in cols) + f"; best {best}")
            for (k, _), xj in zip(cols, gx):
                c = F[s][k]
                if k not in vals:
                    ax.add_patch(plt.Rectangle((xj - 0.5, i - 0.5), 1, 1, fc=SURFACE, ec=GRID, lw=0.6))
                    ax.text(xj, i, "no\ndata", ha="center", va="center", fontsize=5.2, color=INK2, linespacing=0.9)
                    continue
                v = float(c["mean"])
                ax.add_patch(plt.Rectangle((xj - 0.5, i - 0.5), 1, 1, fc=cmap(v), ec=SURFACE, lw=1.5))   # float: cmap(int) indexes the LUT
                txt = "white" if v > 0.55 else INK
                ax.text(xj, i - 0.13, f"{v:.2f}", ha="center", va="center", fontsize=6.6, color=txt,
                        fontweight="bold" if k in best else "normal")
                ax.text(xj, i + 0.25, f"n={c['n']}", ha="center", va="center", fontsize=5.0, color=txt)
                if k in best:
                    ax.add_patch(plt.Rectangle((xj - 0.45, i - 0.45), 0.9, 0.9, fc="none", ec=ORANGE, lw=1.3))
    allx = [xj for gx in xs for xj in gx]
    ax.set_xlim(-0.5, allx[-1] + 0.5)
    ax.set_ylim(len(STATES) - 0.5, -0.5)
    ax.set_xticks([])
    for (gname, cols), gx in zip(GROUPS, xs):     # column labels, then the budget-group header above them
        for (_, lab), xj in zip(cols, gx):
            ax.text(xj, -0.58, lab, ha="center", va="bottom", fontsize=5.8, color=INK2, linespacing=0.95)
        ax.plot([gx[0] - 0.45, gx[-1] + 0.45], [-1.12, -1.12], color=INK2, lw=0.6, clip_on=False)
        ax.text((gx[0] + gx[-1]) / 2, -1.18, gname, ha="center", va="bottom", fontsize=6.3, color=INK)
    ax.set_yticks(range(len(STATES)))
    ax.set_yticklabels(STATES)
    ax.tick_params(length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    # points left out of the equal-horizon group (restart_full had more steps there)
    P = R["preservation"]["swepro-hard2"]
    eq, lt = P["all"]["rest_equal"], P["all"]["rest_longer_restart"]
    note = ("Rows: progress state at the point. Outlined: best in its budget group.\n"
            f"'To step 30': the {eq['n']} of {eq['n'] + lt['n']} points whose base run reached step 20.\n"
            f"At the other {lt['n']}, restart_full had {lt['extra_steps_b']['mean']:.1f} more steps on average\n"
            f"and beat continuing to the end at {lt['b_better']} (lost {lt['a_better']}, tied {lt['tie']}).")
    ax.set_xlabel(note, fontsize=5.6, color=INK2, labelpad=4, linespacing=1.35)
    print("  note:", note.replace("\n", " "))
    return save(fig, "state_action")


def main() -> None:
    for f in (fig_headroom, fig_frontier, fig_state_action):
        for p in f():
            print("wrote", p.relative_to(REPO))


if __name__ == "__main__":
    main()
