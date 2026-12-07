"""Hindsight vs. fresh-repeat oracle frontier (success, cost per task) over lambda. Offline, no model calls.
AI-generated (Claude), Dec 6.

    ~/.cache/cs238/venvs/harness/bin/python -m policies.fresh_frontier [OUT_JSON]

Writes results/cost_frontier/fresh_frontier.json (read by docs/final_report/make_figures.py, Figure 3).

Hindsight oracle (policies/cost_frontier.py oracle_frontier/oracle_at): per task, the plan
(decision point, action) with the best mean reward 1[pass] - lambda*cost over all its repeats, scored
on those same repeats. Recomputed here from run data and checked against
results/cost_frontier/results.json "oracle_frontier" (every point, every lambda range).

Fresh-repeat oracle: the same plans and reward, chosen by cross-fitting as policies/headroom.py
cross_fit() does at lambda = 0. A plan with 3 repeats: fold k (k = 0, 1, 2) chooses with the mean
reward over repeats != k and is scored on repeat k (its success and its cost = base prefix + that
repeat's branch cost). A plan with 1 outcome (stop) uses it for both. Ties: higher mean reward, then
lower mean cost on the choosing repeats, then plan order (first wins), i.e. oracle_at's rule applied
to the choosing repeats. Folds are averaged per task, then tasks are averaged. Evaluated on the
hindsight frontier's lambda grid (breakpoints, midpoints and the tail, as oracle_frontier builds it).
At lambda = 0 checked against results/headroom/results.json means.oracle_cross_fit.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from statistics import mean

from policies import cost_frontier as cf
from policies.evaluate import Episode, _cost

SETS = ("swepro-hard2", "nov25-dev")
REPO = cf.REPO


def episodes(name: str):
    """The episodes and actions cost_frontier.run_dataset uses."""
    spec = cf.dataset_spec(name)
    _, actions, _ = cf.load(spec["train"])
    eps = cf.load(spec["test"])[0] if spec["loto"] else [Episode.load(d) for d in cf._dirs(spec["test"])]
    return eps, actions


def plans(ep: Episode, actions) -> list[dict]:
    """cost_frontier.candidates(), with per-repeat success and cost (prefix + branch cost of that repeat)."""
    out = []
    for c in cf.candidates(ep, actions):
        cp = ep.checkpoints[c["i"]]
        prefix = _cost([e for e in ep.base_entries if e["step"] <= cp["step"]])
        reps = ep.outcomes[(c["label"], c["action"])]
        ys = [float(o.success_fixed) for o in reps]
        cs = [prefix + o.cost_usd for o in reps]
        assert len(ys) in (1, 3), (ep.run_dir, c["label"], c["action"], len(ys))
        assert len(ys) == 3 or c["action"] == "stop", (ep.run_dir, c["label"], c["action"], len(ys))
        assert math.isclose(mean(ys), c["s"], abs_tol=1e-12) and math.isclose(mean(cs), c["c"], rel_tol=1e-12, abs_tol=1e-15)
        out.append(c | {"ys": ys, "cs": cs})
    return out


def lambda_grid(cands) -> list[float]:
    """The lambdas cost_frontier.oracle_frontier evaluates (copied logic, checked below by reproduction)."""
    brk = set()
    for cs in cands:
        for a in cs:
            for b in cs:
                if a["c"] > b["c"] and a["s"] > b["s"]:
                    brk.add((a["s"] - b["s"]) / (a["c"] - b["c"]))
    brk = sorted(brk)
    edges = [0.0] + brk
    lams = edges + [(x + y) / 2 for x, y in zip(edges, edges[1:])] + ([brk[-1] * 2] if brk else [1e6])
    return sorted(set(lams))


def fresh_at(pl: list[list[dict]], lam: float, tie_full_cost: bool = False) -> tuple[float, float]:
    """Fresh-repeat (cross-fit) oracle at lam: mean over tasks of the fold-mean held-out (success, cost).
    tie_full_cost=True breaks ties by the plan's all-repeat mean cost (headroom._pick's p.cost) instead
    of the choosing repeats' mean cost; used only as a check."""
    S, C = [], []
    for ps in pl:
        s_f, c_f = [], []
        for k in range(3):
            def key(p):
                idx = [j for j in range(len(p["ys"])) if j != k] if len(p["ys"]) > 1 else [0]
                ys, cs = [p["ys"][j] for j in idx], [p["cs"][j] for j in idx]
                tie = mean(p["cs"]) if tie_full_cost else mean(cs)
                return (mean(ys) - lam * mean(cs), -tie)
            p = max(ps, key=key)                         # first wins ties, as oracle_at
            j = k if len(p["ys"]) > 1 else 0
            s_f.append(p["ys"][j])
            c_f.append(p["cs"][j])
        S.append(mean(s_f))
        C.append(mean(c_f))
    return mean(S), mean(C)


def dedup(rows: list[tuple[float, float, float]]) -> list[dict]:
    """(lam, s, c) on the grid -> distinct points with their lambda range on the grid (as oracle_frontier)."""
    pts = {}
    for lam, s, c in rows:
        k = (round(s, 9), round(c, 9))
        if k not in pts:
            pts[k] = {"lambda_min": lam, "success": s, "cost_usd": c}
        pts[k]["lambda_max"] = lam
    return sorted(pts.values(), key=lambda p: p["lambda_min"])


def main() -> None:
    R = json.loads((REPO / "results/cost_frontier/results.json").read_text())
    H = json.loads((REPO / "results/headroom/results.json").read_text())["headroom"]
    out = {}
    for name in SETS:
        eps, actions = episodes(name)
        pl = [plans(e, actions) for e in eps]
        cands = [[{k: p[k] for k in ("i", "label", "action", "s", "c", "tokens")} for p in ps] for ps in pl]
        # 1. hindsight frontier reproduced exactly
        mine, ref = cf.oracle_frontier(cands), R[name]["oracle_frontier"]
        assert len(mine) == len(ref), (name, len(mine), len(ref))
        for a, b in zip(mine, ref):
            for m in ("lambda_min", "lambda_max", "success", "cost_usd"):
                assert math.isclose(a[m], b[m], rel_tol=1e-12, abs_tol=1e-15), (name, m, a, b)
        grid = lambda_grid(cands)
        hind = [(lam, *cf.oracle_at(cands, lam)[:2]) for lam in grid]
        assert dedup(hind) == sorted(mine, key=lambda p: p["lambda_min"]) or all(
            math.isclose(x[m], y[m]) for x, y in zip(dedup(hind), sorted(mine, key=lambda p: p["lambda_min"]))
            for m in x), name
        # 2. fresh-repeat on the same grid
        fresh = [(lam, *fresh_at(pl, lam)) for lam in grid]
        s0, c0 = fresh_at(pl, 0.0)
        s0_full, _ = fresh_at(pl, 0.0, tie_full_cost=True)
        want = H[name]["means"]["oracle_cross_fit"]
        print(f"{name}: hindsight frontier reproduced ({len(mine)} points, {len(grid)} grid lambdas); "
              f"fresh-repeat lambda=0 success {s0:.6f} (headroom tie rule {s0_full:.6f}) vs headroom {want:.6f}")
        out[name] = {"tasks": len(eps), "grid": grid, "hindsight": dedup(hind), "fresh": dedup(fresh),
                     "fresh_lambda0": {"success": s0, "cost_usd": c0, "success_headroom_tie_rule": s0_full,
                                       "headroom_cross_fit": want, "match": math.isclose(s0, want, abs_tol=1e-12)}}
        print(f"  {'lambda range':>22} | hindsight succ   cost   | fresh-repeat succ   cost")
        for lam in sorted({p["lambda_min"] for p in out[name]["hindsight"]}):
            h = next(p for p in out[name]["hindsight"] if p["lambda_min"] <= lam <= p["lambda_max"])
            f = fresh_at(pl, lam)
            print(f"  {lam:>9.2f}..{h['lambda_max']:>10.2f} | {h['success']:.3f}  {h['cost_usd']:.5f} | "
                  f"{f[0]:.3f}  {f[1]:.5f}")
        print(f"  fresh-repeat distinct points on the grid: {len(out[name]['fresh'])}")
        for p in out[name]["fresh"]:
            print(f"    lam {p['lambda_min']:.2f}..{p['lambda_max']:.2f}: {p['success']:.3f} ${p['cost_usd']:.5f}")
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "results/cost_frontier/fresh_frontier.json"
    path.write_text(json.dumps(out, indent=1))
    print("wrote", path)


if __name__ == "__main__":
    main()
