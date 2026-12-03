"""Simulated noisy verifier on the STOPGRID data. Offline, no model calls. EXPLORATORY (post-hoc).
AI-generated (Claude), Dec 3. Design written and committed before any of its results were computed.

    python -m policies.verifier_sim                     # runs/swepro-stopgrid -> results/verifier_sim/

Question (reviewer handoff §4.5): is stopping limited by the quality of a completion signal or by
what it costs to get one? STOPGRID graded the agent's files after every step, so we know at which
steps each task is solved. We imagine a verifier the controller can call after a step: it says
"done" with probability TPR when the files are solved and FPR when they are not, independently on
every call (an optimistic assumption: real verifier errors are correlated within a task). The
controller stops at the first "done"; otherwise the agent runs as usual and ends at its own submit
(or step 30). Each call costs c_v dollars, counted in the reward like agent spend.

Fixed before computing results:
- schedule: verify after every k-th step, k in {1, 5}, never at the plain agent's last step (it ends there anyway);
- grid: TPR in {1.0, 0.9, 0.7, 0.5}, FPR in {0, 0.01, 0.02, 0.05, 0.1, 0.2};
- reward = success - lam * (agent $ + verifier $) at lam = 10 (as stopgrid/voi/cost_frontier), against the plain agent;
- outcomes are exact expectations over the verifier's coin flips (no simulation noise); intervals are the
  paired task bootstrap of policies.stopgrid (95%, 2,000 draws, seed 238);
- the free verifier (c_v = 0) shows whether signal quality limits; the break-even price
  c_v* = (free gain) / (lam * expected calls) shows how much a verifier of that quality may cost;
- the largest FPR at which a free verifier still beats the plain agent (bisection), per TPR and k;
- reference points: the per-step TPR / FPR of the observable signals the controller already has
  (visible tests pass, the agent's last check passed, both), pooled over steps before the plain end.
Sanity checks (tests): TPR 1, FPR 0, free, k 1 reproduces the oracle stop; TPR 0, FPR 0 the plain agent.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean

from . import stopgrid as sg

REPO = sg.REPO
OUT = REPO / "results" / "verifier_sim"
LAM = sg.LAM_MAIN
KS = (1, 5)
TPRS = (1.0, 0.9, 0.7, 0.5)
FPRS = (0.0, 0.01, 0.02, 0.05, 0.1, 0.2)


def schedule(t: sg.Task, k: int) -> list[int]:
    """Step indices after which the verifier is called: every k-th step, not the plain agent's last."""
    return [i for i, s in enumerate(t.steps[:-1]) if s.step % k == 0]


def expect(t: sg.Task, tpr: float, fpr: float, k: int, cv: float) -> dict:
    """Exact expected success, total $ (agent + verifier) and verifier calls for one task."""
    p_go, es, ec, calls = 1.0, 0.0, 0.0, 0.0
    sched = schedule(t, k)
    for n, i in enumerate(sched, start=1):
        s = t.steps[i]
        q = tpr if s.solved else fpr
        es += p_go * q * s.solved
        ec += p_go * q * (s.cost + cv * n)
        calls += p_go * q * n
        p_go *= 1 - q
    end = t.steps[-1]
    es += p_go * end.solved
    ec += p_go * (end.cost + cv * len(sched))
    calls += p_go * len(sched)
    return {"success": es, "cost_usd": ec, "calls": calls}


def plain_row(t: sg.Task) -> dict:
    return {"success": float(t.steps[-1].solved), "cost_usd": t.steps[-1].cost, "calls": 0.0}


def reward(r: dict, lam: float = LAM) -> float:
    return r["success"] - lam * r["cost_usd"]


def evaluate(tasks, tpr, fpr, k, cv, lam=LAM) -> dict:
    rows = [expect(t, tpr, fpr, k, cv) for t in tasks]
    base = [plain_row(t) for t in tasks]
    d = [reward(r, lam) - reward(b, lam) for r, b in zip(rows, base)]
    return {"reward_diff": sg.boot_ci(d), "success_diff": mean(r["success"] - b["success"] for r, b in zip(rows, base)),
            "saving_usd": mean(b["cost_usd"] - r["cost_usd"] for r, b in zip(rows, base)),
            "calls": mean(r["calls"] for r in rows)}


def break_even(tasks, tpr, fpr, k, lam=LAM) -> float | None:
    """Verifier price per call ($) at which its expected gain over the plain agent is zero; None if free gain <= 0."""
    free = evaluate(tasks, tpr, fpr, k, 0.0, lam)
    if free["reward_diff"][0] <= 0 or free["calls"] <= 0:
        return None
    return free["reward_diff"][0] / (lam * free["calls"])


def max_fpr(tasks, tpr, k, lam=LAM, iters=40) -> float:
    """Largest FPR at which a free verifier's mean gain over the plain agent is still >= 0 (0 if none)."""
    gain = lambda f: evaluate(tasks, tpr, f, k, 0.0, lam)["reward_diff"][0]  # noqa: E731
    if gain(0.0) < 0:
        return 0.0
    lo, hi = 0.0, 1.0
    if gain(hi) >= 0:
        return 1.0
    for _ in range(iters):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if gain(mid) >= 0 else (lo, mid)
    return lo


def signal_rates(tasks) -> dict:
    """Per-step TPR / FPR of the controller's observable signals, pooled over steps before the plain end."""
    out = {}
    for sig in sg.SIGNALS:
        pts = [(sg.fires(sig, s), s.solved) for t in tasks for s in t.steps[:-1]]
        pos = [f for f, y in pts if y]
        neg = [f for f, y in pts if not y]
        out[sig] = {"tpr": mean(pos) if pos else None, "fpr": mean(neg) if neg else None,
                    "n_solved_steps": len(pos), "n_unsolved_steps": len(neg)}
    return out


def analyze(tasks) -> dict:
    steps = sum(len(t.steps) for t in tasks)
    step_cost = sum(t.steps[-1].cost for t in tasks) / steps
    grid = {}
    for k in KS:
        for tpr in TPRS:
            for fpr in FPRS:
                free = evaluate(tasks, tpr, fpr, k, 0.0)
                be = break_even(tasks, tpr, fpr, k)
                grid[f"k={k} tpr={tpr} fpr={fpr}"] = {
                    "k": k, "tpr": tpr, "fpr": fpr, "free": free, "break_even_usd": be,
                    "break_even_steps": None if be is None else be / step_cost,
                    "at_one_step_cost": evaluate(tasks, tpr, fpr, k, step_cost)}
    oracle = evaluate(tasks, 1.0, 0.0, 1, 0.0)
    return {"n_tasks": len(tasks), "lam": LAM, "mean_step_cost_usd": step_cost,
            "plain_agent_reward": mean(reward(plain_row(t)) for t in tasks),
            "oracle_stop_check": oracle, "grid": grid,
            "max_fpr_free": {f"k={k} tpr={tpr}": max_fpr(tasks, tpr, k) for k in KS for tpr in TPRS},
            "signal_rates": signal_rates(tasks)}


def _ci(c):
    return sg._ci(c)


def write(res: dict, out: Path, runs: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=1))
    f = sg._f
    L = ["# Simulated noisy verifier on the STOPGRID data (exploratory)", "",
         "AI-generated (Claude). Offline, no model calls. Generated by `python -m policies.verifier_sim` from "
         f"`{sg._rel(runs)}/`. **Post-hoc and not pre-registered**: the design (module docstring) was committed "
         "before its results were computed, but after STOPGRID's own results were known. The verifier is "
         "hypothetical, with errors independent across calls (optimistic).", "",
         f"{res['n_tasks']} tasks, λ = {res['lam']:g}. Reward = success − λ·(agent $ + verifier $), compared with the "
         f"plain agent (reward {f(res['plain_agent_reward'])}). Mean agent cost per step ${f(res['mean_step_cost_usd'], 5)}. "
         "Intervals: paired task bootstrap over the exact per-task expectations, 95%, 2,000 draws, seed 238. "
         f"Check: a perfect free verifier called every step gives success diff {f(res['oracle_stop_check']['success_diff'], sign=True)} "
         f"and reward diff {f(res['oracle_stop_check']['reward_diff'][0], sign=True)}, the oracle stop.", "",
         "## Largest false-positive rate at which a free verifier still beats the plain agent", "",
         "| TPR | k = 1 (every step) | k = 5 |", "|---|---:|---:|"]
    for tpr in TPRS:
        L.append(f"| {tpr} | {f(res['max_fpr_free'][f'k=1 tpr={tpr}'], 4)} | {f(res['max_fpr_free'][f'k=5 tpr={tpr}'], 4)} |")
    L += ["", "## Grid", "",
          "Free = verifier costs nothing. Break-even = price per call at which the gain is zero, in $ and in mean agent "
          "steps. Last column: gain when each call costs one mean agent step.", "",
          "| k | TPR | FPR | Free: reward diff [95%] | success diff | saving $/task | calls/task | break-even $ (steps) | 1-step price: reward diff |",
          "|---|---|---|---|---:|---:|---:|---:|---:|"]
    for g in res["grid"].values():
        fr, be = g["free"], g["break_even_usd"]
        bes = "—" if be is None else f"{f(be, 5)} ({f(g['break_even_steps'], 2)})"
        L.append(f"| {g['k']} | {g['tpr']} | {g['fpr']} | {_ci(fr['reward_diff'])} | {f(fr['success_diff'], sign=True)} | "
                 f"{f(fr['saving_usd'], 4)} | {f(fr['calls'], 1)} | {bes} | {f(g['at_one_step_cost']['reward_diff'][0], sign=True)} |")
    L += ["", "## The controller's current signals, read as verifiers (per step, pooled)", "",
          "| Signal | TPR | FPR | solved steps | unsolved steps |", "|---|---:|---:|---:|---:|"]
    for sig, r in res["signal_rates"].items():
        L.append(f"| {sig} | {f(r['tpr'])} | {f(r['fpr'])} | {r['n_solved_steps']} | {r['n_unsolved_steps']} |")
    L.append("")
    (out / "REPORT.md").write_text("\n".join(L))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", type=Path, default=sg.RUNS)
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    tasks, _ = sg.load(a.runs)
    res = analyze(tasks)
    write(res, a.out, a.runs)
    print(f"{len(tasks)} tasks; wrote {a.out}/REPORT.md")


if __name__ == "__main__":
    main()
