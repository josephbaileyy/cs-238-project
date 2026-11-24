"""Report template for the #8 pilot stages. AI-assisted (Claude).

    python -m harness.pilot_report runs/stage1        # (re)write runs/stage1/REPORT.md and report.json

Numbers only: interpretation and the go/no-go decision are the team's. Every stage's
report has a spend section, including the fraction of calls whose prompt exceeds 100k
tokens (Haiku 5.5's higher tier) and their share of the cost (team request, Nov 3),
and any 1-hour cache writes (the harness sends only 5-minute markers). Then:
  stage0  smoke checks: usage mapping, cache reads from call 2 on, measured growth and
          output per step against the estimate, cost against the estimate (flag > 1.5x)
  stage1  base vs lazy-plus-names: held-out failure rate at each checkpoint, per variant
  stage2  outcomes by decision point and action, how often actions differ, baselines,
          and the failed checkpoints to inspect by hand
"""

from __future__ import annotations

import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from . import config as hconfig  # noqa: E402
from . import estimate  # noqa: E402
from .ledger import tiers  # noqa: E402

TOKEN_KEYS = ("input", "cache_write", "cache_read", "output")


def load_json(path: Path):
    if path.suffix == ".gz":
        with gzip.open(path, "rt") as f:
            return json.load(f)
    return json.loads(path.read_text())


def jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text().splitlines() if l] if path.exists() else []


def load_runs(stage_dir: Path) -> list[dict]:
    runs = []
    for d in sorted(p for p in stage_dir.iterdir() if (p / "manifest.json").exists()):
        cps = sorted((load_json(p) for p in (d / "checkpoints").glob("*.json*")), key=lambda c: c["step"]) \
            if (d / "checkpoints").exists() else []
        runs.append({"dir": d, "manifest": load_json(d / "manifest.json"),
                     "summary": load_json(d / "summary.json") if (d / "summary.json").exists() else {"status": "missing"},
                     "ledger": jsonl(d / "ledger.jsonl"), "outcomes": jsonl(d / "outcomes.jsonl"), "checkpoints": cps})
    return runs


def tier_limit(cfg: dict, model: str) -> int | None:
    entry = cfg["prices"].get(model) or {}
    ts = tiers(entry) if entry else []
    return ts[0].get("up_to_prompt_tokens") if len(ts) > 1 else None


# --- every stage ------------------------------------------------------------------

def spend(runs: list[dict], cfg: dict) -> dict:
    entries = [e for r in runs for e in r["ledger"]]
    model = runs[0]["manifest"]["config"]["worker"]["model"] if runs else cfg["worker"]["model"]
    limit = tier_limit(cfg, model) or 100_000
    prompt = lambda e: e.get("prompt_tokens", e["input"] + e["cache_write"] + e["cache_read"])
    over = [e for e in entries if prompt(e) > limit]
    total_cost = sum(e["cost_usd"] for e in entries)
    tok = {k: sum(e[k] for e in entries) for k in TOKEN_KEYS}
    prompt_tokens = tok["input"] + tok["cache_write"] + tok["cache_read"]
    return {
        "model": model, "runs": len(runs), "calls": len(entries), "tokens": tok,
        "raw_tokens": sum(tok.values()), "cost_usd": round(total_cost, 6),
        "cache_read_share_of_prompt": round(tok["cache_read"] / prompt_tokens, 4) if prompt_tokens else None,
        "tier_limit_prompt_tokens": limit,
        "calls_over_limit": len(over),
        "fraction_calls_over_limit": round(len(over) / len(entries), 4) if entries else 0.0,
        "cost_share_over_limit": round(sum(e["cost_usd"] for e in over) / total_cost, 4) if total_cost else 0.0,
        "cache_write_1h_tokens": sum(e.get("cache_write_1h", 0) for e in entries),
        "per_run": [{"run_id": r["manifest"]["run_id"], "status": r["summary"].get("status"),
                     "calls": len(r["ledger"]), "cost_usd": round(sum(e["cost_usd"] for e in r["ledger"]), 6),
                     "wall_seconds": r["summary"].get("wall_seconds")} for r in runs],
    }


# --- stage 0 ------------------------------------------------------------------------

def _assistant_usages(run_dir: Path) -> list[dict]:
    out = []
    for f in sorted((run_dir / "trajectories").glob("*.json*")):
        for m in load_json(f).get("messages", []):
            u = ((m.get("extra") or {}).get("response") or {}).get("usage")
            if m.get("role") == "assistant" and u:
                out.append(u)
    return out


def _slope(xs, ys) -> float | None:
    if len(xs) < 2:
        return None
    mx, my = mean(xs), mean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else None


def stage0(runs: list[dict]) -> dict:
    checks, measured = {}, {}
    # 1. litellm's raw (uncached) input matches our input = prompt - cache read - cache write
    mismatches, compared = 0, 0
    for r in runs:
        for u in _assistant_usages(r["dir"]):
            text = (u.get("prompt_tokens_details") or {}).get("text_tokens")
            if text is None:
                continue
            compared += 1
            ours = u["prompt_tokens"] - (u.get("cache_read_input_tokens") or 0) - (u.get("cache_creation_input_tokens") or 0)
            mismatches += ours != text
    checks["usage_mapping"] = {"calls_compared": compared, "mismatches": mismatches,
                               "ok": compared > 0 and mismatches == 0}
    base = [e for r in runs if r["manifest"]["schedule"]["checkpoints"] != [1]
            for e in r["ledger"] if e["branch"] == "base"]
    later = [e for e in base if e["step"] > 1]
    checks["cache_reads_from_call_2"] = {"calls": len(later), "with_cache_read": sum(e["cache_read"] > 0 for e in later),
                                         "ok": bool(later) and all(e["cache_read"] > 0 for e in later)}
    checks["no_1h_cache_writes"] = {"ok": all(e.get("cache_write_1h", 0) == 0 for r in runs for e in r["ledger"])}
    if base:
        steps = [e["step"] for e in base]
        prompts = [e.get("prompt_tokens", e["input"] + e["cache_write"] + e["cache_read"]) for e in base]
        measured = {"calls": len(base), "first_prompt_tokens": prompts[0],
                    "growth_per_step": _slope(steps, prompts), "output_per_step": mean(e["output"] for e in base),
                    "cost_usd": sum(e["cost_usd"] for e in base)}
        central = estimate.segment(estimate.SCENARIOS["central"]["p0"], len(base), estimate.SCENARIOS["central"])
        model = base[0]["model"]
        est = central.cost.get(model)
        measured["estimate_central_cost_usd"] = est
        measured["cost_ratio_to_central_estimate"] = (measured["cost_usd"] / est) if est else None
        checks["within_1_5x_of_central_estimate"] = {
            "ok": None if est is None else measured["cost_usd"] <= 1.5 * est,
            "note": "re-plan if false (DRY_RUN_PLAN.md, gate 1)"}
    return {"checks": checks, "measured": measured,
            "estimate_scenarios": {k: v for k, v in estimate.SCENARIOS.items()}}


# --- stage 1 ------------------------------------------------------------------------

def _point_class(cp_label: str, kind: str) -> str:
    return cp_label if kind == "fixed" else "early (submitted or exited before a scheduled step)"


def stage1(runs: list[dict]) -> dict:
    cells = defaultdict(list)            # (variant, decision point class) -> per-checkpoint records
    per_task = defaultdict(list)
    for r in runs:
        variant = r["manifest"]["prompt_variant"]
        kinds = {c["label"]: c.get("kind", "fixed") for c in r["checkpoints"]}
        for row in r["outcomes"]:
            if row["action"] != "stop":
                continue
            h = row["heldout"]
            rec = {"fail_fixed": not h["all_passed_fixed"], "fail_original": not h["all_passed_original"],
                   "visible_pass": bool((row.get("visible") or {}).get("all_passed")),
                   "submitted": bool(row.get("submitted_at_checkpoint"))}
            if "parts" in h:   # combined tasks: fraction of components solved (partial credit)
                rec["parts_solved_fixed"] = h["parts_passed_fixed"] / h["parts"]
            cls = _point_class(row["decision_point"], kinds.get(row["decision_point"], "fixed"))
            cells[(variant, cls)].append(rec)
            per_task[(r["manifest"]["task_id"], variant, cls)].append(rec)

    def summarize(recs):
        return {"n": len(recs), **{k: round(mean(x[k] for x in recs), 3) for k in recs[0]}} if recs else {"n": 0}

    return {"by_variant_and_checkpoint": {f"{v} | {c}": summarize(rs) for (v, c), rs in sorted(cells.items())},
            "by_task": {f"{t} | {v} | {c}": summarize(rs) for (t, v, c), rs in sorted(per_task.items())},
            "target_band": "README: base failure rate at checkpoints of roughly 30-70%"}


# --- stage 2 ------------------------------------------------------------------------

def stage2(runs: list[dict], supplements: Path | None = None) -> dict:
    """supplements: a directory of extra-arm-only runs (stage2-restart-full) merged into
    the episodes they were made from."""
    from policies.baselines import EXTRA_ACTIONS, baselines
    from policies.evaluate import Episode, evaluate, has_action, supplements_for

    episodes = [Episode.load(r["dir"], supplements_for(r["dir"], supplements))
                for r in runs if r["summary"].get("status") == "complete"]
    by_action = defaultdict(list)
    spreads = []
    unsolved = []
    for ep in episodes:
        for cp in ep.checkpoints:
            label = cp["label"]
            means = {}
            for (dp, action), reps in ep.outcomes.items():
                if dp != label:
                    continue
                means[action] = mean(o.success_fixed for o in reps)
                by_action[(_point_class(label, cp.get("kind", "fixed")), action)].append(means[action])
            if means:
                spreads.append({"task": ep.task_id, "decision_point": label,
                                "spread": round(max(means.values()) - min(means.values()), 3),
                                "best": max(means, key=means.get), "worst": min(means, key=means.get)})
            stop = ep.outcomes.get((label, "stop"))
            if stop and not stop[0].success_fixed:
                unsolved.append({"task": ep.task_id, "run": ep.run_dir.name, "decision_point": label,
                                 "step": cp["step"], "visible_pass": bool((cp.get("visible") or {}).get("all_passed")),
                                 "submitted": bool(cp.get("submitted"))})
    extra = [a for a in EXTRA_ACTIONS if episodes and all(has_action(e, a) for e in episodes)]
    results = evaluate(baselines(extra_actions=extra), episodes, lambdas=(0.0, 1.0, 10.0, 100.0)) if episodes else {}
    return {
        "episodes": len(episodes),
        "success_by_point_and_action": {f"{p} | {a}": {"tasks": len(v), "mean_success_fixed": round(mean(v), 3)}
                                        for (p, a), v in sorted(by_action.items())},
        "decision_points": len(spreads),
        "decision_points_where_actions_differ": sum(s["spread"] > 0 for s in spreads),
        "spreads": spreads,
        "natural_unsolved_checkpoints": len(unsolved),
        "unsolved_checkpoints_to_inspect": unsolved,
        "baselines": {name: r["summary"] for name, r in results.items()},
    }


# --- markdown ---------------------------------------------------------------------------

def _md_spend(s: dict) -> list[str]:
    t = s["tokens"]
    return [
        "## Spend", "",
        f"- Model `{s['model']}`: {s['runs']} runs, {s['calls']} calls, **${s['cost_usd']:.4f}**.",
        f"- Tokens: {t['input']:,} uncached input, {t['cache_write']:,} cache write, {t['cache_read']:,} cache read, "
        f"{t['output']:,} output ({s['raw_tokens']:,} raw). Cache reads are "
        f"{(s['cache_read_share_of_prompt'] or 0) * 100:.1f}% of prompt tokens.",
        f"- **Calls with a prompt over {s['tier_limit_prompt_tokens']:,} tokens: {s['calls_over_limit']} "
        f"({s['fraction_calls_over_limit'] * 100:.1f}% of calls), {s['cost_share_over_limit'] * 100:.1f}% of the cost.**",
        f"- 1-hour cache-write tokens: {s['cache_write_1h_tokens']} (expected 0).", "",
        "| Run | Status | Calls | Cost ($) | Wall (s) |", "|---|---|---:|---:|---:|",
        *[f"| {r['run_id']} | {r['status']} | {r['calls']} | {r['cost_usd']:.4f} | {r['wall_seconds']} |" for r in s["per_run"]],
        ""]


def to_markdown(stage: str, report: dict) -> str:
    lines = [f"# Pilot {stage} report (#8)", "",
             "Generated by `harness/pilot_report.py`. Numbers only; interpretation and the decision for the next "
             "gate are the team's. AI-generated tables (Claude).", ""]
    lines += _md_spend(report["spend"])
    if stage == "stage0":
        s0 = report["stage0"]
        lines += ["## Smoke checks (gate 1)", "", "| Check | Result | Detail |", "|---|---|---|"]
        for name, c in s0["checks"].items():
            ok = c.get("ok")
            detail = ", ".join(f"{k}={v}" for k, v in c.items() if k != "ok")
            lines.append(f"| {name} | {'ok' if ok else ('n/a' if ok is None else '**FAIL**')} | {detail} |")
        m = s0["measured"]
        if m:
            lines += ["", "| Measured (base trajectory) | Value | Estimate (central / high) |", "|---|---:|---:|",
                      f"| first prompt (tokens) | {m['first_prompt_tokens']:,} | {estimate.SCENARIOS['central']['p0']:,} / {estimate.SCENARIOS['high']['p0']:,} |",
                      f"| growth per step (tokens) | {m['growth_per_step']:.0f} | {estimate.SCENARIOS['central']['growth']:,} / {estimate.SCENARIOS['high']['growth']:,} |"
                      if m["growth_per_step"] is not None else "| growth per step | n/a | |",
                      f"| output per step (tokens) | {m['output_per_step']:.0f} | {estimate.SCENARIOS['central']['out']:,} / {estimate.SCENARIOS['high']['out']:,} |",
                      f"| cost ($) | {m['cost_usd']:.4f} | {m['estimate_central_cost_usd'] or 0:.4f} (central, same call count) |"]
    if stage == "stage1" or stage.startswith("probe-"):
        s1 = report["stage1"]
        lines += ["## Held-out failure rate at each checkpoint, by prompt variant", "",
                  f"Target band ({s1['target_band']}).", "",
                  "| Variant \\| checkpoint | n | Fail (fixed checker) | Fail (original checker) | Visible pass | Submitted |",
                  "|---|---:|---:|---:|---:|---:|"]
        for k, v in s1["by_variant_and_checkpoint"].items():
            lines.append(f"| {k} | {v['n']} | {v.get('fail_fixed', '')} | {v.get('fail_original', '')} | "
                         f"{v.get('visible_pass', '')} | {v.get('submitted', '')} |")
        lines += ["", "<details><summary>Per task</summary>", "", "| Task \\| variant \\| checkpoint | n | Fail (fixed) | Fail (original) |",
                  "|---|---:|---:|---:|"]
        lines += [f"| {k} | {v['n']} | {v.get('fail_fixed', '')} | {v.get('fail_original', '')} |" for k, v in s1["by_task"].items()]
        lines += ["", "</details>"]
    if "stage2" in report:
        s2 = report["stage2"]
        lines += ["## Go/no-go inputs", "",
                  f"- Episodes: {s2['episodes']}. Natural unsolved checkpoints (held-out fail when stopping): "
                  f"**{s2['natural_unsolved_checkpoints']}**.",
                  f"- Decision points where actions lead to different expected outcomes: "
                  f"**{s2['decision_points_where_actions_differ']} of {s2['decision_points']}**.", "",
                  "| Decision point \\| action | Tasks | Mean held-out success (fixed) |", "|---|---:|---:|"]
        lines += [f"| {k} | {v['tasks']} | {v['mean_success_fixed']} |" for k, v in s2["success_by_point_and_action"].items()]
        lines += ["", "| Baseline | Success (fixed) | Success (original) | False acceptance | Tokens | Cost ($) |",
                  "|---|---:|---:|---:|---:|---:|"]
        lines += [f"| {n} | {b['success_fixed']:.3f} | {b['success_original']:.3f} | {b['false_acceptance']:.3f} | "
                  f"{b['tokens']:.0f} | {b['cost_usd']:.4f} |" for n, b in s2["baselines"].items()]
        lines += ["", "## Failed checkpoints to inspect by hand (before fitting anything)", "",
                  "| Task | Run | Decision point | Step | Visible pass | Submitted |", "|---|---|---|---:|---|---|"]
        lines += [f"| {u['task']} | {u['run']} | {u['decision_point']} | {u['step']} | {u['visible_pass']} | {u['submitted']} |"
                  for u in s2["unsolved_checkpoints_to_inspect"]]
    return "\n".join(lines) + "\n"


def write(stage_dir: Path, cfg: dict | None = None) -> dict:
    cfg = cfg or hconfig.load()
    stage = stage_dir.name
    runs = load_runs(stage_dir)
    report = {"stage": stage, "spend": spend(runs, cfg)}
    # Extra-arm runs are analysed together with the stage2-issues runs they extend.
    s2_runs, s2_sup = runs, stage_dir.parent / "stage2-restart-full"
    if stage == "stage2-restart-full":
        s2_runs, s2_sup = load_runs(stage_dir.parent / "stage2-issues"), stage_dir
    if stage == "stage0":
        report["stage0"] = stage0(runs)
    elif stage == "stage1" or stage.startswith("probe-"):
        report["stage1"] = stage1(runs)
    elif stage.startswith("stage2"):
        report["stage2"] = stage2(s2_runs, s2_sup if stage.startswith("stage2-") else None)
    elif stage == "heldout-issues":   # same tables as stage 2; the policy comparison is policies/heldout_eval.py
        report["stage2"] = stage2(runs, None)
    (stage_dir / "report.json").write_text(json.dumps(report, indent=1, default=str) + "\n")
    (stage_dir / "REPORT.md").write_text(to_markdown(stage, report))
    return report


if __name__ == "__main__":
    print(write(Path(sys.argv[1]))["spend"])
