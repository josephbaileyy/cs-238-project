"""Final-report figures from the committed results.json files. No model calls, no run data.
AI-generated (Claude).

    ~/.cache/cs238/venvs/harness/bin/python docs/final_report/make_figures.py

Writes docs/final_report/figures/{headroom,frontier,state_action}.{pdf,png}, sized for one
column (3.3 in wide). Reads:
  results/headroom/results.json                 fig. headroom
  results/cost_frontier/results.json            fig. frontier
  results/progress/swepro-hard2/results.json    fig. state_action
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


# --- c. success by progress state and action ---------------------------------------------------

ACTIONS = ("continue", "reset_context", "rollback", "restart", "restart_full", "stop")
STATES = ("done", "partial", "none", "broken")


def fig_state_action() -> list[Path]:
    r = load("results/progress/swepro-hard2/results.json")
    S, N = r["success_by_state"], r["n_by_state"]
    cmap = LinearSegmentedColormap.from_list("seq", SEQ)
    fig, ax = plt.subplots(figsize=(WIDTH, 1.95))
    best_note = []
    print("state_action swepro-hard2: state, best action(s), continue")
    for i, s in enumerate(STATES):
        vals = {a: S[s][a] for a in ACTIONS if S[s].get(a) is not None and N[s][a] > 0}
        top = max(vals.values())
        best = [a for a, v in vals.items() if abs(v - top) < 1e-9]
        print(f"  {s}: best {best} {top:.3f}; continue {vals['continue']:.3f}; n {N[s]}")
        if "continue" not in best:
            best_note.append(f"{s}: {', '.join(best)} {top:.2f} > continue {vals['continue']:.2f}")
        for j, a in enumerate(ACTIONS):
            v, n = S[s].get(a), N[s][a]
            if v is None or n == 0:
                ax.add_patch(plt.Rectangle((j - 0.5, i - 0.5), 1, 1, fc=SURFACE, ec=GRID, lw=0.6))
                ax.text(j, i, "no data", ha="center", va="center", fontsize=5.5, color=INK2)
                continue
            ax.add_patch(plt.Rectangle((j - 0.5, i - 0.5), 1, 1, fc=cmap(float(v)), ec=SURFACE, lw=1.5))   # float: cmap(int) indexes the LUT
            txt = "white" if v > 0.55 else INK
            ax.text(j, i - 0.12, f"{v:.2f}", ha="center", va="center", fontsize=6.8, color=txt,
                    fontweight="bold" if a in best else "normal")
            ax.text(j, i + 0.24, f"n={n}", ha="center", va="center", fontsize=5.2, color=txt)
            if a in best:
                ax.add_patch(plt.Rectangle((j - 0.46, i - 0.46), 0.92, 0.92, fc="none", ec=ORANGE, lw=1.4))
    ax.set_xlim(-0.5, len(ACTIONS) - 0.5)
    ax.set_ylim(len(STATES) - 0.5, -0.5)
    ax.set_xticks(range(len(ACTIONS)))
    ax.set_xticklabels([a.replace("_", "_\n") for a in ACTIONS], fontsize=6)
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(STATES)))
    ax.set_yticklabels(STATES)
    ax.tick_params(length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    note = ("Rows: progress state at the decision point. Outlined: best in the row (ties included).\n"
            + ("Continue is best or tied in every state." if not best_note else
               "Continue is not best in " + "; ".join(best_note) + "."))
    ax.set_xlabel(note, fontsize=5.8, color=INK2, labelpad=4, linespacing=1.4)
    print("  note:", note)
    return save(fig, "state_action")


def main() -> None:
    for f in (fig_headroom, fig_frontier, fig_state_action):
        for p in f():
            print("wrote", p.relative_to(REPO))


if __name__ == "__main__":
    main()
