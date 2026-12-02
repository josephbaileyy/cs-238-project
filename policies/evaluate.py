"""Evaluate recovery policies offline on collected outcome tables (issue #7).

    python -m policies.evaluate RUN_DIR [RUN_DIR ...] [--lambdas 0 1 10 100] [--json out.json]

Each RUN_DIR is one harness run (one task, one base trajectory): outcomes.jsonl,
ledger.jsonl and checkpoints/*.json as written by harness/run.py.

--supplements DIR: a directory of extra-arm-only runs (harness/run.py checkpoints_from,
e.g. runs/stage2-restart-full). Each one's outcomes and ledger are merged into the
episode it was made from (matched by manifest "checkpoints_from" run name), so arms
added later (restart_full) are evaluated on the same decision points.

How a policy is played on an episode:
- It is asked for an action at each decision point of the base trajectory, in order.
- "continue" at a decision point that has a later one follows the base trajectory to it.
  The runner records exactly that segment as continue repeat 0, so this needs no extra data.
- Any other action, or "continue" at the last decision point, ends the episode with
  that action's branches; "stop" ends it with the current files and no rollout.
- The terminal action's outcome is the MEAN over its recorded repeats (an expectation
  over the worker's randomness), and its cost is the base trajectory's cost up to the
  decision point plus the mean branch cost.

Metrics per policy, averaged per task first and then over tasks:
  success_fixed      held-out success: behavioral tests and the FIXED checker
  success_original   the same with the ORIGINAL RefactorBench checker
  false_acceptance   visible tests pass at the end but held-out (fixed) fails
  tokens, cost_usd   raw tokens (input + cache write + cache read + output) and
                     price-weighted cost from the ledger
  reward(lambda)     success_fixed - lambda * cost_usd, swept over --lambdas to trace the
                     success/cost frontier (README: sweep the weight, don't fix one)
AI-assisted (Claude); see policies/README.md.
"""

from __future__ import annotations

import argparse
import gzip
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from .baselines import EXTRA_ACTIONS, Observation, Policy, baselines

TOKEN_KEYS = ("input", "cache_write", "cache_read", "output")


def _read_json(path: Path):
    if path.suffix == ".gz":
        with gzip.open(path, "rt") as f:
            return json.load(f)
    return json.loads(path.read_text())


def _rows(run_dir: Path) -> list[dict]:
    return [json.loads(l) for l in (run_dir / "outcomes.jsonl").read_text().splitlines() if l]


def _ledger(run_dir: Path) -> list[dict]:
    f = run_dir / "ledger.jsonl"
    return [json.loads(l) for l in f.read_text().splitlines() if l] if f.exists() else []


def supplements_for(run_dir: Path, root: Path | None) -> list[Path]:
    """Extra-arm-only runs under root that were made from run_dir's checkpoints."""
    if not root or not Path(root).is_dir():
        return []
    out = []
    for m in sorted(Path(root).glob("*/manifest.json")):
        src = json.loads(m.read_text()).get("checkpoints_from")
        if src and Path(src).name == Path(run_dir).name and (m.parent / "outcomes.jsonl").exists():
            out.append(m.parent)
    return out


def has_action(ep: "Episode", action: str) -> bool:
    """Every decision point of the episode has outcomes for action."""
    return all((c["label"], action) in ep.outcomes for c in ep.checkpoints)


def _tokens(entries) -> int:
    return sum(e[k] for e in entries for k in TOKEN_KEYS)


NO_VISIBLE_TESTS = "(no visible tests for this task)"   # harness/swepro.py visible() marker


def has_visible_tests(vis: dict) -> bool:
    """False only when the task has no visible tests at all, a fact known before the run.
    The harness then reports all_passed False; without this, the POMDP read it as a failure."""
    return (vis or {}).get("output_tail") != NO_VISIBLE_TESTS


def _cost(entries) -> float:
    return sum(e["cost_usd"] for e in entries)


@dataclass
class Outcome:
    success_fixed: bool
    success_original: bool
    visible_pass: bool
    tokens: int          # spent by this branch only (0 for stop)
    cost_usd: float


@dataclass
class Episode:
    run_dir: Path
    task_id: str
    step_cap: int
    checkpoints: list[dict]                       # decision points, base-trajectory order
    outcomes: dict[tuple[str, str], list[Outcome]]  # (decision point, action) -> repeats
    base_entries: list[dict]                      # ledger entries of the base trajectory
    branch_steps: int = 10                        # [schedule] branch_steps (20 on DeepSWE)

    @classmethod
    def load(cls, run_dir: Path, supplements=()) -> "Episode":
        run_dir = Path(run_dir)
        manifest = json.loads((run_dir / "manifest.json").read_text())
        ledger, rows = _ledger(run_dir), _rows(run_dir)
        cps = sorted((_read_json(p) for p in (run_dir / "checkpoints").glob("*.json*")),
                     key=lambda c: c["step"])   # plain (harness output) or gzipped (runs/ in the repo)
        labels = {c["label"] for c in cps}
        have = {(r["decision_point"], r["action"]) for r in rows}
        for sup in supplements:   # extra-arm-only runs made from this run's checkpoints
            sup_rows = _rows(Path(sup))
            clash = {(r["decision_point"], r["action"]) for r in sup_rows} & have
            if clash or not {r["decision_point"] for r in sup_rows} <= labels:
                raise ValueError(f"{sup} does not fit {run_dir}: {sorted(clash) or 'unknown decision points'}")
            rows += sup_rows
            have |= {(r["decision_point"], r["action"]) for r in sup_rows}
            ledger += [e for e in _ledger(Path(sup)) if e["branch"] != "base"]
        base = [e for e in ledger if e["branch"] == "base"]
        by_branch = defaultdict(list)
        for e in ledger:
            by_branch[e["branch"]].append(e)
        steps = {c["label"]: c["step"] for c in cps}
        nxt = {c["label"]: (cps[i + 1]["step"] if i + 1 < len(cps) else None) for i, c in enumerate(cps)}

        index = {(r["decision_point"], r["action"], r["repeat"]): r for r in rows}

        def resolve(r: dict) -> Outcome:
            reused = r.get("reused_from", "")
            if reused.startswith("restart repeat"):      # rollback at the first decision point
                return resolve(index[(r["decision_point"], "restart", int(reused.split()[-1]))])
            if reused.startswith("base steps"):          # continue repeat 0 = base segment
                lo, hi = steps[r["decision_point"]], nxt[r["decision_point"]]
                spent = [e for e in base if lo < e["step"] <= hi]
            elif r["action"] == "stop":
                spent = []
            else:
                spent = by_branch[f"{r['decision_point']}-{r['action']}-r{r['repeat']}"]
            h = r["heldout"]
            return Outcome(success_fixed=bool(h["all_passed_fixed"]), success_original=bool(h["all_passed_original"]),
                           visible_pass=bool((r.get("visible") or {}).get("all_passed")),
                           tokens=_tokens(spent), cost_usd=_cost(spent))

        outcomes = defaultdict(list)
        for r in sorted(rows, key=lambda r: r["repeat"]):
            outcomes[(r["decision_point"], r["action"])].append(resolve(r))
        return cls(run_dir, manifest["task_id"], manifest["schedule"]["step_cap"], cps, dict(outcomes), base,
                   manifest["schedule"].get("branch_steps", 10))

    def observation(self, i: int, history: tuple) -> Observation:
        cp = self.checkpoints[i]
        vis = cp.get("visible") or {}
        counts = vis.get("counts") or {}
        return Observation(label=cp["label"], kind=cp.get("kind", "fixed"), step=cp["step"],
                           steps_left=self.step_cap - cp["step"], is_last=i + 1 == len(self.checkpoints),
                           submitted=bool(cp.get("submitted")), visible_pass=bool(vis.get("all_passed")),
                           visible_failed=counts.get("failed", 0) + counts.get("error", 0),
                           tokens_so_far=_tokens([e for e in self.base_entries if e["step"] <= cp["step"]]),
                           history=history, visible_passed=counts.get("passed", -1),
                           visible_tests=has_visible_tests(vis), branch_steps=self.branch_steps)


def rollout(policy: Policy, ep: Episode) -> dict:
    """Play the policy on one episode; return the terminal choice and its expected outcome."""
    history: tuple = ()
    for i, cp in enumerate(ep.checkpoints):
        obs = ep.observation(i, history)
        action = policy.act(obs)
        if action == "continue" and not obs.is_last:
            history += (obs.visible_pass,)
            continue
        reps = ep.outcomes.get((cp["label"], action))
        if not reps:
            raise KeyError(f"{ep.run_dir}: no outcomes for {action} at {cp['label']}")
        prefix = [e for e in ep.base_entries if e["step"] <= cp["step"]]
        return {"task_id": ep.task_id, "decision_point": cp["label"], "decision_kind": cp.get("kind", "fixed"),
                "action": action, "repeats": len(reps),
                "success_fixed": mean(o.success_fixed for o in reps),
                "success_original": mean(o.success_original for o in reps),
                "false_acceptance": mean(o.visible_pass and not o.success_fixed for o in reps),
                "tokens": _tokens(prefix) + mean(o.tokens for o in reps),
                "cost_usd": _cost(prefix) + mean(o.cost_usd for o in reps)}
    raise ValueError(f"{ep.run_dir}: no decision points")


METRICS = ("success_fixed", "success_original", "false_acceptance", "tokens", "cost_usd")


def evaluate(policies: list[Policy], episodes: list[Episode], lambdas=(0.0,)) -> dict:
    """Per-policy metrics, averaged within each task and then across tasks."""
    out = {}
    for policy in policies:
        per_task = defaultdict(list)
        for ep in episodes:
            per_task[ep.task_id].append(rollout(policy, ep))
        task_means = {t: {m: mean(r[m] for r in rs) for m in METRICS} for t, rs in per_task.items()}
        summary = {m: mean(tm[m] for tm in task_means.values()) for m in METRICS}
        summary["reward"] = {str(l): summary["success_fixed"] - l * summary["cost_usd"] for l in lambdas}
        actions = defaultdict(int)
        for rs in per_task.values():
            for r in rs:
                actions[f"{r['action']}@{r['decision_point']}"] += 1
        out[policy.name] = {"summary": summary, "per_task": task_means, "choices": dict(actions),
                            "tasks": len(task_means), "episodes": sum(map(len, per_task.values()))}
    return out


def frontier(results: dict, lambdas) -> dict:
    """Best policy for each cost weight lambda (reward = success_fixed - lambda * cost_usd)."""
    return {str(l): max(results, key=lambda p: results[p]["summary"]["reward"][str(l)]) for l in lambdas}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--lambdas", nargs="*", type=float, default=[0.0, 1.0, 10.0, 100.0])
    ap.add_argument("--json", type=Path)
    ap.add_argument("--supplements", type=Path, help="directory of extra-arm-only runs to merge")
    args = ap.parse_args()
    episodes = [Episode.load(r, supplements_for(r, args.supplements)) for r in args.runs]
    extra = [a for a in EXTRA_ACTIONS if episodes and all(has_action(e, a) for e in episodes)]
    results = evaluate(baselines(extra_actions=extra), episodes, args.lambdas)
    print(f"{len(episodes)} episodes, {len({e.task_id for e in episodes})} tasks")
    print(f"{'policy':28} {'succ(fixed)':>11} {'succ(orig)':>10} {'false-acc':>9} {'tokens':>10} {'cost $':>8}")
    for name, r in results.items():
        s = r["summary"]
        print(f"{name:28} {s['success_fixed']:11.3f} {s['success_original']:10.3f} {s['false_acceptance']:9.3f} "
              f"{s['tokens']:10.0f} {s['cost_usd']:8.4f}")
    print("frontier (best policy per lambda):", json.dumps(frontier(results, args.lambdas)))
    if args.json:
        args.json.write_text(json.dumps({"results": results, "frontier": frontier(results, args.lambdas)}, indent=1))


if __name__ == "__main__":
    main()
