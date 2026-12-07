"""Final-report figures from the committed results.json files. No model calls, no run data.
AI-generated (Claude).

    ~/.cache/cs238/venvs/harness/bin/python docs/final_report/make_figures.py

Writes the five figures final_report.tex includes, docs/final_report/figures/
{state_action,frontier,headroom}_simple.pdf, roc.pdf and stopgrid.pdf, each exactly as wide as it prints in the paper
(\fignarrow, \figfull, \figapp times the 5.5 in text width), so LaTeX includes it at 1:1 scale. Reads:
  results/headroom/results.json                 fig. headroom (five datasets)
  results/deepswe/analysis/results.json         fig. headroom (DeepSWE row; same code, `python -m policies.deepswe`)
  results/cost_frontier/results.json            fig. frontier (hindsight oracle, POMDPs, baselines)
  results/cost_frontier/fresh_frontier.json     fig. frontier (fresh-repeat oracle; `python -m policies.fresh_frontier`)
  results/structure/results.json                fig. state_action (equal step budget; policies/structure.py)
  results/voi/roc_points.json                   fig. roc (per-point done scores; `python -m policies.voi_roc`, needs runs/)
  results/voi/results.json                      fig. roc (AUCs and intervals, checked against the points)
  results/stopgrid/results.json                 fig. stopgrid (step-by-step stopping rules; `python -m policies.stopgrid`,
                                                checked against tab:stopgrid)
Each figure's numbers are printed to stdout so they can be checked against FACTS.md. After saving, a
check fails loudly if the PDF would be scaled in the paper or if any text would not print at 7 to 7.5 pt.
Dec 4: the *_simple figures (first made outside this script, commit 9c37f0f) are now made here.
Dec 6: one style for all figures (the paper's Times; fixed colours per role, matching figures/timeline.tex;
the paper's names: hindsight / fresh-repeat oracle, Pro 4k / Pro 32k, italic action names).
"""

from __future__ import annotations

import json
import math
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
from matplotlib.transforms import offset_copy  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "figures"
TEXTWIDTH = 5.5   # in, neurips_2026.sty (\linewidth in the built PDF is 397.485 pt = 5.5 in)
# Print widths come from the \figfull / \fignarrow / \figapp macros in final_report.tex, so each figure is
# drawn at exactly the width the paper prints it at.
_TEX = (Path(__file__).resolve().parent / "final_report.tex").read_text()
def _macro(m: str, default: float | None = None) -> float:
    hit = re.search(r"\\newcommand\{\\%s\}\{([\d.]+)\\linewidth\}" % m, _TEX)
    if hit is None and default is None:
        raise SystemExit(f"final_report.tex has no \\{m} macro")
    return float(hit.group(1)) if hit else default


PRINT_IN = {"state_action_simple": _macro("fignarrow") * TEXTWIDTH,
            "frontier_simple": _macro("figfull", 1.0) * TEXTWIDTH,   # side-by-side panels, full text width
            "headroom_simple": _macro("figapp") * TEXTWIDTH,
            "roc": _macro("figfull", 1.0) * TEXTWIDTH,                # three panels, full text width
            "stopgrid": _macro("figapp") * TEXTWIDTH}
MIN_PT, MAX_PT = 7.0, 7.5     # every printed text size: 7.5 pt labels, 7 pt ticks, legends, notes
MAX_SCALE_DEV = 0.01          # the PDF must print within 1% of its own size

# One palette for all four figures (figures/timeline.tex uses the same blue as tlctrl). Fixed meanings:
# BLUE = the controller and the oracles (hindsight: solid, filled circles; fresh-repeat: dashed, hollow
# diamonds); GREEN = the POMDPs (progress: solid, filled; status: dashed, hollow); INK / GRAY = always-continue,
# the agent's own stop and other fixed baselines; ORANGE only for "best in its group" in Figure 2.
INK, INK2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
BLUE, GREEN, ORANGE, GRAY = "#257de0", "#00b894", "#f47230", "#8c8c8c"
SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]

# Dataset names as in the paper's text.
NAMES = {"nov25-dev": "SWE-rebench", "nov25-heldout": "SWE-rebench held-out",
         "swepro-hard": "Pro 4k", "swepro-hard2": "Pro 32k",
         "swepro-heldout": "Pro held-out", "deepswe": "DeepSWE"}
HINDSIGHT, FRESH = "hindsight oracle", "fresh-repeat oracle"

plt.rcParams.update({
    # the paper's serif (neurips_2026.sty sets Times; the PDF body is NimbusRomNo9L, a Times clone)
    "font.family": "serif", "font.serif": ["Times New Roman", "Times", "Nimbus Roman", "STIXGeneral"],
    "mathtext.fontset": "stix", "axes.unicode_minus": True,
    "font.size": 7.5, "axes.titlesize": 7.5, "axes.labelsize": 7.5, "xtick.labelsize": 7, "ytick.labelsize": 7,
    "legend.fontsize": 7, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
    "ytick.color": INK2, "text.color": INK, "axes.spines.top": False, "axes.spines.right": False,
    "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "xtick.major.size": 2.5, "ytick.major.size": 2.5, "xtick.major.pad": 2, "ytick.major.pad": 2,
    "pdf.fonttype": 42, "ps.fonttype": 42, "savefig.dpi": 300, "figure.facecolor": SURFACE,
})


def load(rel: str) -> dict:
    return json.loads((REPO / rel).read_text())


def save(fig, name: str) -> list[Path]:
    """Save the PDF at its own size, then fail if it would be scaled in the paper or any text would print
    outside MIN_PT..MAX_PT."""
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / f"{name}.pdf"
    sizes = [t.get_fontsize() for t in fig.findobj(matplotlib.text.Text) if t.get_visible() and t.get_text().strip()]
    for leg in fig.legends + [a.get_legend() for a in fig.axes if a.get_legend()]:
        sizes += [t.get_fontsize() for t in leg.get_texts()]
    fig.savefig(p, facecolor=SURFACE, metadata={"CreationDate": None})   # no tight bbox: the size is the print size
    plt.close(fig)
    box = re.search(rb"/MediaBox \[\s*0 0 ([\d.]+) ([\d.]+)\s*\]", p.read_bytes())
    w_in, h_in = float(box.group(1)) / 72, float(box.group(2)) / 72
    scale = PRINT_IN[name] / w_in
    lo, hi = min(sizes) * scale, max(sizes) * scale
    print(f"  {name}: {w_in:.3f} x {h_in:.3f} in, printed at {PRINT_IN[name]:.3f} in (x{scale:.3f}); "
          f"text {lo:.2f} to {hi:.2f} pt")
    if abs(scale - 1) > MAX_SCALE_DEV:
        raise SystemExit(f"{name}: the PDF is {w_in:.3f} in wide but prints at {PRINT_IN[name]:.3f} in (x{scale:.3f})")
    if lo < MIN_PT - 0.05 or hi > MAX_PT + 0.05:
        raise SystemExit(f"{name}: text prints at {lo:.2f} to {hi:.2f} pt, outside {MIN_PT} to {MAX_PT} pt")
    return [p]


def grid(ax, axis="both"):
    """Axis treatment shared by the frontier and headroom plots: light grid, no top/right spines."""
    ax.grid(axis=axis, color=GRID, lw=0.6)
    ax.set_axisbelow(True)


def _signed(x, _=None) -> str:
    return "0" if abs(x) < 1e-9 else (f"+{x:.1f}" if x > 0 else f"\u2212{-x:.1f}")


# --- a. headroom ---------------------------------------------------------------------------

# (key, label, marker, filled, interval line style, offset): both oracles in the controller blue,
# told apart by marker and dash
ORACLES = (("oracle_in_sample", HINDSIGHT, "o", True, "-", -0.17),
           ("oracle_cross_fit", FRESH, "D", False, (0, (2.2, 1.2)), 0.17))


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

    fig, ax = plt.subplots(figsize=(PRINT_IN["headroom_simple"], 1.78), layout="constrained")
    fig.get_layout_engine().set(w_pad=0.02, h_pad=0.02)
    ys = [0, 1, 2, 3, 4, 5.45]          # DeepSWE set apart (different agent budget, kept apart in the paper)
    print("headroom: dataset, tasks, always-continue, [key diff [ci]]")
    for (n, tasks, ac, d), y in zip(rows, ys):
        row = [n, str(tasks), f"{ac:.3f}"]
        for key, _, mk, filled, ls, dy in ORACLES:
            v, lo, hi = d[key]
            ax.plot([lo, hi], [y + dy] * 2, color=BLUE, lw=1.2, ls=ls, solid_capstyle="butt", dash_capstyle="butt",
                    zorder=2)
            ax.plot(v, y + dy, mk, color=BLUE, ms=4.0 if filled else 4.2, mfc=BLUE if filled else SURFACE, mec=BLUE,
                    mew=1.0, zorder=3)
            row.append(f"{key} {v:+.3f} [{lo:+.3f}, {hi:+.3f}]")
        print("  " + "; ".join(row))
    ax.axhline(4.72, color=GRID, lw=0.8)
    ax.axvline(0, color=INK, lw=0.8, zorder=1)
    ax.set_yticks(ys)
    ax.set_yticklabels([f"{NAMES[r[0]]} ({r[1]})" for r in rows], color=INK, fontsize=7.5)
    ax.set_ylim(ys[-1] + 0.5, -0.5)
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel(r"gain in success over always-continue ($\lambda = 0$)")
    ax.set_xlim(-0.15, 0.4)
    ax.xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(0.1))
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(_signed))
    grid(ax, "x")
    ax.spines["left"].set_visible(False)
    handles = [Line2D([], [], color=BLUE, marker=mk, ms=4.0 if f else 4.2, mfc=BLUE if f else SURFACE, mec=BLUE,
                      mew=1.0, lw=1.2, ls=ls, label=lab) for _, lab, mk, f, ls, _ in ORACLES]
    ax.legend(handles=handles, loc="lower left", bbox_to_anchor=(-0.02, 1.0), ncol=2, frameon=False,
              handlelength=2.2, handletextpad=0.4, columnspacing=1.2, borderaxespad=0.2)
    return save(fig, "headroom_simple")


# --- b. cost-success frontier -----------------------------------------------------------------

# (key, label, color, marker, filled, zorder): the three that sit together at the right are
# drawn hollow with distinct shapes so coinciding points stay visible (accept-submit on top).
BASELINES = (("always-continue", "always-continue", INK, "o", True, 9),
             ("accept-submit", "agent's own stop", INK, "^", False, 11),
             ("stop-on-submit-and-visible-pass", "stop at submit if visible tests pass", GRAY, "s", False, 10),
             ("fixed-stop", "stop at the first decision point", GRAY, "v", True, 9))
# (baseline, label, text offset in points, alignment, leader start on the text box, leader end above the
# marker centre in points or None to stop 3.5 pt short of it): leader labels for the three baselines that sit
# together at the top right of the Pro 32k panel. The agent's-own-stop leader ends at its triangle's apex so it
# passes above the status POMDP's circle just left of the triangle.
LEADERS = (("always-continue", "always-continue", (4, 20), "right", (0.97, 0), None),
           ("accept-submit", "agent's own stop", (-40, 16), "right", (1.0, 0.3), 3.0),
           ("stop-on-submit-and-visible-pass", "stop at submit if\nvisible tests pass", (7, -42), "right", (0.97, 1),
            None))
# (key, label, line width, line style, marker, marker size, filled)
POMDPS = (("progress-exact", "progress POMDP", 1.5, "-", "o", 3.2, True),
          ("pomdp-exact", "status POMDP", 1.0, (0, (3, 1.6)), "o", 4.4, False))


def _mark(color, filled):
    return {"color": color, "mfc": color if filled else "none", "mec": SURFACE if filled else color,
            "mew": 0.8 if filled else 1.0}


def _pomdp_style(lw, ls, mk, ms, filled):
    return {"color": GREEN, "lw": lw, "ls": ls, "marker": mk, "ms": ms, "mfc": GREEN if filled else SURFACE,
            "mec": SURFACE if filled else GREEN, "mew": 0.6 if filled else 0.9}


# Fresh-repeat oracle frontier (policies/fresh_frontier.py): blue, dashed, hollow diamonds as in the oracle-gains figure (fig:oracle).
FRESH_PTS = load("results/cost_frontier/fresh_frontier.json")
FRESH_STYLE = {"color": BLUE, "lw": 1.0, "ls": (0, (2.2, 1.2)), "marker": "D", "ms": 2.6, "mfc": SURFACE,
               "mec": BLUE, "mew": 0.8}


# The lambdas section 2 says we test ("We test $\lambda \in \{0, 10, ...\}$"): the POMDP lines use exactly these.
_m = re.search(r"We test \$\\lambda \\in \\\{([0-9, ]+)\\\}\$", _TEX)
assert _m, "final_report.tex no longer says 'We test $\\lambda \\in \\{...\\}$'; update fig_frontier"
TEXT_LAMS = [float(x) for x in _m.group(1).split(",")]


def fig_frontier() -> list[Path]:
    R = load("results/cost_frontier/results.json")
    sets = ("swepro-hard2", "nov25-dev")
    fig, axes = plt.subplots(1, 2, figsize=(PRINT_IN["frontier_simple"], 2.45), sharey=True)
    lams = None
    for ax, n in zip(axes, sets):
        r = R[n]
        fr = r["oracle_frontier"]
        ax.plot([p["cost_usd"] for p in fr], [p["success"] for p in fr], color=BLUE, lw=1.5, marker="o", ms=2.8,
                zorder=3, solid_joinstyle="round")
        print(f"frontier {n}: oracle frontier {len(fr)} points, success {fr[0]['success']:.3f}..{fr[-1]['success']:.3f}")
        fq = FRESH_PTS[n]["fresh"]       # lambda order (fresh_frontier.py); same lambda grid as the hindsight line
        ax.plot([p["cost_usd"] for p in fq], [p["success"] for p in fq], zorder=2.8, **FRESH_STYLE)
        print(f"  fresh-repeat: {len(fq)} points, success {fq[0]['success']:.3f}..{fq[-1]['success']:.3f}")
        for key, _, lw, ls, mk, ms, filled in POMDPS:
            d = {L: v for L, v in r["fitted"][key].items() if float(L) in TEXT_LAMS}
            assert sorted(float(L) for L in d) == sorted(TEXT_LAMS), (n, key, list(r["fitted"][key]))
            lams = list(d)
            ax.plot([d[L]["cost_usd"] for L in d], [d[L]["success_fixed"] for L in d],
                    zorder=4 if key == "progress-exact" else 3.5, **_pomdp_style(lw, ls, mk, ms, filled))
            print(f"  {key}: " + ", ".join(f"lam {float(L):g} {d[L]['success_fixed']:.3f} ${d[L]['cost_usd']:.4f}"
                                           for L in d))
        for key, lab, col, mk, filled, z in BASELINES:
            b = r["baselines"][key]
            ax.plot(b["cost_usd"], b["success_fixed"], mk, ms=5.5, zorder=z, **_mark(col, filled))
            print(f"  {key}: success {b['success_fixed']:.3f}, ${b['cost_usd']:.4f}")
        if n == "swepro-hard2":   # these three sit within $0.0012 at the same success: label them with leaders
            for key, text, off, ha, rel, apex in LEADERS:
                b = r["baselines"][key]
                to = ax.transData if apex is None else offset_copy(ax.transData, fig=fig, y=apex, units="points")
                ax.annotate(text, (b["cost_usd"], b["success_fixed"]), xycoords=to, xytext=off,
                            textcoords="offset points", ha=ha, va="center", fontsize=7, color=INK, linespacing=1.0,
                            zorder=12, arrowprops={"arrowstyle": "-", "color": INK2, "lw": 0.5, "shrinkA": 1,
                                                   "shrinkB": 3.5 if apex is None else 0, "relpos": rel})
            # direction of lambda along the progress POMDP line (from near its lambda = 30 point toward 100)
            ax.annotate("", xy=(0.0131, 0.580), xytext=(0.0173, 0.679),
                        arrowprops={"arrowstyle": "-|>,head_length=0.35,head_width=0.18", "color": INK2, "lw": 0.7,
                                    "shrinkA": 0, "shrinkB": 0})
            ax.text(0.0176, 0.695, r"larger $\lambda$", ha="left", va="center", fontsize=7, color=INK2)
        ax.set_title(f"{NAMES[n]}, {r['tasks']} development tasks", loc="left", color=INK, pad=4)
        ax.set_ylim(0.5, 1.0)
        ax.yaxis.set_major_locator(matplotlib.ticker.MultipleLocator(0.1))
        ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(nbins=5, steps=[1, 2, 5, 10]))
        ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:g}"))
        ax.set_xlabel("cost per task (USD)", labelpad=2)
        grid(ax)
    lam_txt = ", ".join(f"{float(L):g}" for L in lams)
    axes[0].set_ylabel("success rate (hidden tests)")
    axes[1].tick_params(axis="y", labelleft=False)
    lines = [Line2D([], [], color=BLUE, lw=1.5, marker="o", ms=2.8, label=HINDSIGHT),
             Line2D([], [], label=FRESH, **FRESH_STYLE)]
    lines += [Line2D([], [], label=lab, **_pomdp_style(lw, ls, mk, ms, f)) for _, lab, lw, ls, mk, ms, f in POMDPS]
    pts = [Line2D([], [], marker=mk, ls="", ms=5.5, label=lab, **_mark(c, f)) for _, lab, c, mk, f, _ in BASELINES]
    kw = dict(frameon=True, framealpha=1.0, edgecolor="none", facecolor=SURFACE, handlelength=2.0, handletextpad=0.4,
              labelspacing=0.3, borderpad=0.2, borderaxespad=0.3)
    axes[0].legend(handles=lines, loc="lower right", **kw)
    axes[1].legend(handles=pts, loc="lower right", **kw)
    fig.tight_layout(pad=0.15, w_pad=1.0)
    print(f"  POMDPs traced over lambda = {lam_txt} (leave-one-task-out)")
    return save(fig, "frontier_simple")


# --- c. success by progress state and action, at equal step budget ---------------------------

# Nov 30: actions are grouped by step budget (policies/structure.py): 10-step branches; the rest of
# the run, where both arms run to step 30 (always-continue from the point vs. restart_full, only at
# points whose base run reached step 20); stop. Dec 4: cells with n < MIN_N are hatched grey, show only
# n (no rate) and are never outlined; cells with no points are blank with a dashed border. Each group
# header names the points its rows use; the counts are computed from the data and checked below.
# Dec 6: transposed (actions as rows, in italics as in the paper; progress states as columns).
STATES = ("done", "partial", "none", "broken")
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
    groups = ((f"up to 10 more steps, from all {total} points ({tot('rollback')} for rollback)",
               (("continue", "continue"), ("reset_context", "reset"), ("rollback", "rollback"), ("restart", "restart"))),
              (f"to step 30, from the {eq} points on runs that reached step 20",
               (("continue_to_end_eq", "continue"), ("restart_full_eq", "restart_full"))),
              (f"no more steps, at all {total} points", (("stop", "stop"),)))
    print("  headers: " + " | ".join(g for g, _ in groups))
    W = PRINT_IN["state_action_simple"]
    labw, bw = 0.58, 0.46                      # action labels, narrow 'broken' column (in)
    cw = (W - labw - bw - 0.02) / 3            # the three wide state columns fill the print width
    colw = [cw, cw, cw, bw]
    rh, gh, top, bot = 0.20, 0.165, 0.34, 0.20
    nrows = sum(len(c) for _, c in groups)
    H = top + len(groups) * gh + nrows * rh + bot
    fig = plt.figure(figsize=(W, H))
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis("off")
    xs = [labw + sum(colw[:j]) for j in range(4)]           # left edge of each state column
    ax.text(labw + sum(colw) / 2, 0.02, "progress state at the decision point", ha="center", va="top", color=INK)
    for j, s in enumerate(STATES):
        ax.text(xs[j] + colw[j] / 2, top - 0.03, s, ha="center", va="bottom", color=INK)
    print(f"state_action swepro-hard2 (equal budget): state, group, cells; best among n >= {MIN_N}")
    best = {}                                  # (group, state) -> best keys among cells with n >= MIN_N
    for gname, cols in groups:
        for s in STATES:
            solid = {k: F[s][k]["mean"] for k, _ in cols if F[s][k]["n"] >= MIN_N and F[s][k]["mean"] is not None}
            m = max(solid.values()) if solid else None
            best[gname, s] = [k for k, v in solid.items() if len(cols) > 1 and abs(v - m) < 1e-9]
            print(f"  {s} | {gname.split(',')[0]}: " + ", ".join(
                f"{k} {F[s][k]['mean']:.3f} (n={F[s][k]['n']})" if F[s][k]["n"] > 0 and F[s][k]["mean"] is not None
                else f"{k} no data" for k, _ in cols) + f"; best {best[gname, s]}")
    y = top
    for gname, cols in groups:
        ax.text(0.02, y + gh - 0.035, gname, ha="left", va="bottom", fontsize=7, color=INK2)
        y += gh
        for k, lab in cols:
            ax.text(labw - 0.06, y + rh / 2, lab, ha="right", va="center", color=INK, style="italic")
            for j, s in enumerate(STATES):
                c = F[s][k]
                x0, w = xs[j], colw[j]
                cx, cy = x0 + w / 2, y + rh / 2
                if c["n"] == 0 or c["mean"] is None:      # no decision points: blank, dashed border
                    ax.add_patch(plt.Rectangle((x0 + 0.03, y + 0.025), w - 0.06, rh - 0.05, fc=SURFACE, ec=GRAY,
                                               lw=0.5, ls=(0, (2, 1.5))))
                    ax.text(cx, cy, "no data", ha="center", va="center", fontsize=7, color=INK2)
                    continue
                v, nn = float(c["mean"]), c["n"]
                if nn < MIN_N:                            # too few points: neutral hatched fill, n only, never outlined
                    ax.add_patch(plt.Rectangle((x0, y), w, rh, fc=PALE, ec="#c4c4c4", lw=0, hatch="//////"))
                    ax.add_patch(plt.Rectangle((x0, y), w, rh, fc="none", ec=SURFACE, lw=1.5))
                    ax.text(cx, cy, f"n={nn}", ha="center", va="center", fontsize=7, color=INK2,
                            bbox={"fc": PALE, "ec": "none", "pad": 0.5})
                    continue
                ax.add_patch(plt.Rectangle((x0, y), w, rh, fc=cmap(v), ec=SURFACE, lw=1.5))  # float: cmap(int) indexes the LUT
                txt = SURFACE if v > 0.55 else INK
                isbest = k in best[gname, s]
                ax.text(cx - 0.01, cy, f"{v:.2f}", ha="right", va="center", color=txt,
                        fontweight="bold" if isbest else "normal")
                ax.text(cx + 0.035, cy, f"n={nn}", ha="left", va="center", fontsize=7, color=txt)
                if isbest:
                    ax.add_patch(plt.Rectangle((x0 + 0.012, y + 0.012), w - 0.024, rh - 0.024, fc="none", ec=ORANGE,
                                               lw=1.3))
            y += rh
    handles = [Patch(fc=PALE, ec="#c4c4c4", hatch="//////", lw=0, label=f"n < {MIN_N}, rate not shown"),
               Patch(fc=SURFACE, ec=ORANGE, lw=1.3, label="best in its budget group")]
    ax.legend(handles=handles, loc="lower center", bbox_to_anchor=((labw + sum(colw) / 2) / W, 0.0), ncol=2,
              frameon=False, handlelength=1.3, handleheight=0.9, handletextpad=0.4, columnspacing=1.0,
              borderaxespad=0.0)
    return save(fig, "state_action_simple")


# --- d. ROC curves for detecting done points -----------------------------------------------

# Section 3.3 / fig:roc: AUC of "done" at unsubmitted decision points, for all observations together
# (naive Bayes, leave one task out) and for visible tests alone (fixed direction, no fitting).
ROC_SETS = ("nov25-dev", "swepro-hard", "swepro-hard2")
ROC_VIS = "visible tests pass"
ROC_CURVES = (("all_observations", "all observations", {"color": BLUE, "lw": 1.5, "ls": "-", "marker": None}),
              (ROC_VIS, "visible tests alone", {"color": GRAY, "lw": 1.0, "ls": (0, (3, 1.6)), "marker": "s",
                                                "ms": 3.0, "mfc": SURFACE, "mec": GRAY, "mew": 0.8}))
GUESS_STYLE = {"color": INK2, "lw": 0.6, "ls": (0, (1, 1.5))}


def _roc(scores: list, done: list) -> tuple[list, list, float]:
    """ROC vertices (false-positive rate, true-positive rate), one per distinct score from high to low, and the
    area under the straight lines joining them, which is the AUC with ties counted half (policies/voi.py auc)."""
    P, N = sum(done), len(done) - sum(done)
    fpr, tpr, tp, fp = [0.0], [0.0], 0, 0
    for s in sorted(set(scores), reverse=True):
        tp += sum(1 for x, y in zip(scores, done) if x == s and y)
        fp += sum(1 for x, y in zip(scores, done) if x == s and not y)
        fpr.append(fp / N)
        tpr.append(tp / P)
    area = sum((fpr[i] - fpr[i - 1]) * (tpr[i] + tpr[i - 1]) / 2 for i in range(1, len(fpr)))
    return fpr, tpr, area


def fig_roc() -> list[Path]:
    pts = load("results/voi/roc_points.json")
    V = load("results/voi/results.json")["datasets"]
    fig, axes = plt.subplots(1, 3, figsize=(PRINT_IN["roc"], 1.95), sharey=True)
    print("roc: dataset, points, done; per curve AUC [95% interval] (results.json; recomputed from the points)")
    for ax, n in zip(axes, ROC_SETS):
        p, det = pts[n], V[n]["detect"]["done"]
        assert det["mode"] == "leave-one-task-out", (n, det["mode"])
        done = p["done"]
        ref = {"all_observations": det["nb_out_of_sample"], ROC_VIS: det["fixed"][ROC_VIS]}
        ax.plot([0, 1], [0, 1], zorder=1, **GUESS_STYLE)
        handles = []
        for key, lab, st in ROC_CURVES:
            fpr, tpr, area = _roc(p[key], done)
            r = ref[key]
            assert (r["points"], r["positives"]) == (len(done), sum(done)), (n, key)
            assert abs(area - r["auc"]) < 1e-12, f"{n} {key}: ROC area {area} but results.json AUC {r['auc']}"
            ax.plot(fpr, tpr, clip_on=False, zorder=3 if key == "all_observations" else 2, solid_joinstyle="miter",
                    **st)
            txt = f"AUC {r['auc']:.2f} [{r['ci'][0]:.2f}, {r['ci'][1]:.2f}]"
            handles.append(Line2D([], [], label=txt, **st))
            print(f"  {n} {key}: {txt} (area from points {area:.6f}); {len(fpr) - 1} thresholds")
        ax.set_title(f"{NAMES[n]} ({len(done)} points, {sum(done)} done)", loc="left", color=INK, pad=4)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        for a in (ax.xaxis, ax.yaxis):
            a.set_major_locator(matplotlib.ticker.MultipleLocator(0.5))
            a.set_minor_locator(matplotlib.ticker.MultipleLocator(0.25))
            a.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:g}"))
        ax.tick_params(which="minor", length=0)
        ax.grid(which="both", color=GRID, lw=0.6)
        ax.set_axisbelow(True)
        ax.set_xlabel("share of not-done points flagged", labelpad=2)
        ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(-0.02, -0.31), frameon=False, handlelength=2.0,
                  handletextpad=0.4, labelspacing=0.25, borderpad=0.0, borderaxespad=0.0)
    axes[0].set_ylabel("share of done points flagged")
    for ax in axes[1:]:
        ax.tick_params(axis="y", labelleft=False)
    keys = [Line2D([], [], label=lab, **st) for _, lab, st in ROC_CURVES] + [Line2D([], [], label="guessing",
                                                                                 **GUESS_STYLE)]
    fig.legend(handles=keys, loc="upper center", ncol=3, frameon=False, handlelength=2.0, handletextpad=0.4,
               columnspacing=1.5, borderaxespad=0.1)
    fig.subplots_adjust(left=0.075, right=0.985, top=0.81, bottom=0.315, wspace=0.12)
    return save(fig, "roc")


# --- e. step-by-step stopping rules (Appendix C) ----------------------------------------------

# Success against cost per task on the STOPGRID run (policies/stopgrid.py), with the line of equal reward at
# lambda = 10 through the agent's own stop. Every point is checked against tab:stopgrid as printed.
STOP_LAM = 10.0
STOP_FIXED = {"marker": "o", "ms": 3.6, "color": GRAY, "mfc": "none", "mec": GRAY, "mew": 0.8}
# (results key, label, marker, size, colour, filled, zorder)
STOP_POINTS = (("plain_agent", "agent's own stop", "^", 5.5, INK, False, 6),
               ("oracle_stop", "oracle: stop at first solved step", "o", 5.0, BLUE, True, 7),
               ("primary_loto_rule", "rule chosen on the other 23 tasks", "s", 4.2, INK, True, 6),
               ("pomdp_at_lam_main", "stopping POMDP", "o", 5.0, GREEN, True, 6))
# tab:stopgrid row label -> results key; the agent's own stop has only a reward in the table
STOP_TABLE = {"Agent's own stop": "plain_agent", "Oracle: stop at first solved step": "oracle_stop",
              "Rule chosen on the other 23 tasks": "primary_loto_rule", "Stopping POMDP": "pomdp_at_lam_main",
              "Stop when visible tests pass": "visible-pass (k=0)"}


def _table_rows(label: str) -> dict[str, list[str]]:
    """Cells of the tabular in the table with this label, keyed by the first cell, as printed in the .tex."""
    m = re.search(r"\\label\{%s\}.*?\\midrule(.*?)\\bottomrule" % re.escape(label), _TEX, re.S)
    assert m, f"final_report.tex has no table {label}"
    rows = {}
    for line in m.group(1).split(r"\\"):
        cells = [c.strip() for c in line.split("&")]
        if len(cells) > 1:
            rows[cells[0]] = cells[1:]
    return rows


def _num(cell: str) -> float:
    return float(re.match(r"\$?([+-]?[\d.]+)", cell).group(1))


def fig_stopgrid() -> list[Path]:
    R = load("results/stopgrid/results.json")
    sweep = R["lambda_sweep"][f"{STOP_LAM:.1f}"]
    base = R["plain_agent"]
    s0, c0 = base["success"], base["cost_usd"]
    # (success, cost per task, reward at lambda) for every policy; success change and saving are against the
    # agent's own stop, as in results.json and the table
    pt = {"plain_agent": (s0, c0), "oracle_stop": (R["oracle_stop"]["success"], R["oracle_stop"]["cost_usd"])}
    for k in ("primary_loto_rule", "pomdp_at_lam_main"):
        pt[k] = (s0 + R[k]["success_diff"][0], c0 - R[k]["saving_usd"])
    for k, r in R["rules"].items():
        pt[k] = (s0 + r["success_diff"][0], c0 - r["saving_usd"])
    sweep_name = {"plain_agent": "plain agent", "oracle_stop": "oracle stop (first solved)",
                  "primary_loto_rule": "rule chosen leave-one-task-out",
                  "pomdp_at_lam_main": "stopping POMDP (leave-one-task-out)", **{k: f"rule {k}" for k in R["rules"]}}
    reward = {}
    for k, (s, c) in pt.items():
        reward[k] = s - STOP_LAM * c
        assert abs(reward[k] - sweep[sweep_name[k]]) < 1e-9, (k, reward[k], sweep[sweep_name[k]])
    assert len(R["rules"]) == 9 and R["describe"]["n"] == R["n_tasks"] == 24
    assert abs(R["oracle_saving_usd"] - (c0 - pt["oracle_stop"][1])) < 1e-12

    # tab:stopgrid as printed: caption baseline, then success change, saving, share of the oracle's saving, reward
    cap = re.search(r"\\caption\{([^}]*)\}\s*\\label\{tab:stopgrid\}", _TEX)
    assert cap and f"{s0:.3f} success at \\${c0:.4f} per task" in cap.group(1), "tab:stopgrid caption baseline"
    rows = _table_rows("tab:stopgrid")
    assert set(rows) == set(STOP_TABLE), sorted(rows)
    osave = c0 - pt["oracle_stop"][1]
    for lab, k in STOP_TABLE.items():
        dsucc, saving, share, rew = rows[lab]
        assert rew == f"{reward[k]:.3f}", (lab, rew, reward[k])
        if k == "plain_agent":
            assert dsucc == saving == share == "--", lab
            continue
        s, c = pt[k]
        assert abs(_num(dsucc) - (s - s0)) < 5e-4, (lab, dsucc, s - s0)
        assert saving == f"{c0 - c:.4f}", (lab, saving, c0 - c)
        assert share == f"{(c0 - c) / osave:.2f}", (lab, share, (c0 - c) / osave)
        if k in R["rules"] or k in ("primary_loto_rule", "pomdp_at_lam_main"):
            src = R["rules"][k] if k in R["rules"] else R[k]
            lo, hi = src["success_diff"][1:]
            assert f"[{lo:+.3f}, {hi:+.3f}]" in dsucc, (lab, dsucc, lo, hi)
            assert abs(src["capture"] - (c0 - c) / osave) < 1e-9, (lab, src["capture"])
    # the caption's claims: the oracle loses nothing; every runnable policy loses solves; above the line = beats
    assert pt["oracle_stop"][0] == s0 and pt["oracle_stop"][1] < c0
    assert all(pt[k][0] < s0 for k in pt if k not in ("plain_agent", "oracle_stop")), "a runnable rule lost nothing"
    above = sorted(k for k in pt if k != "plain_agent" and reward[k] > reward["plain_agent"])
    assert above == ["oracle_stop"], above

    print(f"stopgrid: lambda {STOP_LAM:g}, policy: success, cost per task, reward "
          f"(line of equal reward: success = {reward['plain_agent']:.3f} + {STOP_LAM:g} x cost)")
    for k, (s, c) in pt.items():
        print(f"  {k}: {s:.3f}, ${c:.4f}, {reward[k]:.3f}")

    fig, ax = plt.subplots(figsize=(PRINT_IN["stopgrid"], 2.15))
    fig.subplots_adjust(left=0.135, right=0.985, top=0.975, bottom=0.165)
    xlim, ylim = (0.004, 0.024), (0.2, 0.75)
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    line = lambda x: reward["plain_agent"] + STOP_LAM * x   # noqa: E731
    ax.plot(xlim, [line(x) for x in xlim], color=INK2, lw=0.8, ls=(0, (4, 2)), zorder=2)
    # the label sits on the line, rotated to its printed slope (axes limits and figure size are fixed above)
    (x0, y0), (x1, y1) = ax.transData.transform([(xlim[0], line(xlim[0])), (xlim[1], line(xlim[1]))])
    ax.text(0.0072, line(0.0072), r"equal reward at $\lambda = %g$" % STOP_LAM, rotation=math.degrees(
        math.atan2(y1 - y0, x1 - x0)), rotation_mode="anchor", ha="left", va="bottom", fontsize=7, color=INK2,
        transform=offset_copy(ax.transData, fig=fig, y=1.5, units="points"))
    for k in R["rules"]:
        ax.plot(pt[k][1], pt[k][0], ls="", zorder=4, **STOP_FIXED)
    for k, _, mk, ms, col, filled, z in STOP_POINTS:
        ax.plot(pt[k][1], pt[k][0], mk, ms=ms, zorder=z, **_mark(col, filled))
    # the two visible-pass rules (k = 0 is tab:stopgrid's last row, k = 2 waits two more steps) share a label
    vp = [pt[f"visible-pass (k={k})"] for k in (0, 2)]
    assert vp[0][0] == vp[1][0]
    ax.annotate("stop when visible\ntests pass", ((vp[0][1] + vp[1][1]) / 2, vp[0][0]), xytext=(0, 5),
                textcoords="offset points", ha="center", va="bottom", fontsize=7, color=INK2, linespacing=1.0)
    ax.xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(0.005))
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:g}"))
    ax.yaxis.set_major_locator(matplotlib.ticker.MultipleLocator(0.1))
    ax.set_xlabel("cost per task (USD)", labelpad=2)
    ax.set_ylabel("success rate (hidden tests)")
    grid(ax)
    handles = [Line2D([], [], marker=mk, ls="", ms=ms, label=lab, **_mark(col, f))
               for _, lab, mk, ms, col, f, _ in STOP_POINTS]
    handles.append(Line2D([], [], ls="", label="fixed rules (9)", **STOP_FIXED))
    ax.legend(handles=handles, loc="lower right", frameon=True, framealpha=1.0, edgecolor="none",
              facecolor=SURFACE, handlelength=1.0, handletextpad=0.4, labelspacing=0.3, borderpad=0.2,
              borderaxespad=0.3)
    return save(fig, "stopgrid")


def main() -> None:
    for f in (fig_state_action, fig_frontier, fig_headroom, fig_roc, fig_stopgrid):
        for p in f():
            print("wrote", p.relative_to(REPO))


if __name__ == "__main__":
    main()
