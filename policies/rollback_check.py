"""Does rollback help at all? Offline, no model calls. AI-assisted (Claude), Nov 28.

Only decision points after the first count: at the first one rollback returns to the
start, which is restart's state, and the harness reuses restart's samples there.
At each remaining point, compare rollback's held-out success rate (over its repeats)
with continue, reset_context, restart and stop from the same state.

    python -m policies.rollback_check runs/stage2-issues/stage2-issues-* runs/swepro-hard/*
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

from .evaluate import Episode

OTHERS = ("continue", "reset_context", "restart", "stop")


def rate(outs) -> float | None:
    return mean(o.success_fixed for o in outs) if outs else None


def points(ep: Episode) -> list[dict]:
    out = []
    for i, cp in enumerate(ep.checkpoints):
        if i == 0:
            continue
        lab = cp["label"]
        rb = rate(ep.outcomes.get((lab, "rollback"), []))
        if rb is None:
            continue
        others = {a: rate(ep.outcomes.get((lab, a), [])) for a in OTHERS}
        others = {a: r for a, r in others.items() if r is not None}
        best_other = max(others.values())
        out.append({"task": ep.task_id, "point": lab, "rollback": rb, **others, "best_other": best_other,
                    "rollback_vs_best": "win" if rb > best_other else "tie" if rb == best_other else "loss",
                    "rollback_vs_continue": ("win" if rb > others["continue"] else
                                             "tie" if rb == others["continue"] else "loss"),
                    "tie_kind": (None if rb != best_other else "all_succeed" if rb == 1 else
                                 "all_fail" if rb == 0 else "partial")})
    return out


def summarize(pts: list[dict]) -> dict:
    if not pts:
        return {"points": 0}
    count = lambda k, v: sum(p[k] == v for p in pts)
    return {"points": len(pts), "tasks": len({p["task"] for p in pts}),
            "mean_success": {a: round(mean(p[a] for p in pts if a in p), 3) for a in ("rollback",) + OTHERS},
            "vs_best_other": {v: count("rollback_vs_best", v) for v in ("win", "tie", "loss")},
            "vs_continue": {v: count("rollback_vs_continue", v) for v in ("win", "tie", "loss")},
            "ties": {v: count("tie_kind", v) for v in ("all_succeed", "all_fail", "partial")},
            "rollback_wins_at": [f'{p["task"]} {p["point"]}' for p in pts if p["rollback_vs_best"] == "win"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    groups = defaultdict(list)
    for r in args.runs:
        if ".partial-" in r.name or not (r / "summary.json").exists():
            continue
        groups[r.parent.name] += points(Episode.load(r))
    res = {g: summarize(p) for g, p in groups.items()}
    res["all"] = summarize([p for ps in groups.values() for p in ps])
    print(json.dumps(res, indent=1))
    if args.json:
        args.json.write_text(json.dumps({"summary": res, "points": groups}, indent=1))


if __name__ == "__main__":
    main()
