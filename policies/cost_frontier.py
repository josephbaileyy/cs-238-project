"""Cost-success frontier, termination lag and a simple stopper (Nov 30). Offline, no model calls.
AI-assisted (Claude); see policies/README.md.

    python -m policies.cost_frontier                 # writes results/cost_frontier/

For each dataset behind results/progress/*/REPORT.md (same run globs, same supplements):

1. Frontier: (mean held-out success, mean $ per task) of every baseline in
   policies.baselines, the fitted POMDP (policies.pomdp) and progress POMDP
   (policies.progress), each at a sweep of lambda and evaluated exactly as those modules
   do (leave-one-task-out on dev sets; fitted on the dev set and played on the held-out
   sets), and the oracle at every lambda where its choice changes (exact breakpoints).
2. Termination lag: how often a decision point is already "done" (stopping there passes
   the held-out tests), how much always-continue spends after the first such point, and
   how often continuing from a done point ends not solved.
3. Stopper: rules "stop at the first decision point where <conditions on run-time signals>,
   else continue", chosen to minimize cost at no loss of success on the training tasks
   (leave-one-task-out, or the dev set for the held-out sets).
4. Lambda table (Nov 30): reward of always-continue, accept-submit, the primary stop
   baseline, both POMDPs and the oracle at lambda 0, 10, 30, 100, 300, with the paired
   95% interval of each POMDP vs. the best baseline. Checked against
   results/progress/*/results.json, which must include those lambdas.

Every number in REPORT.md comes from results.json, which this script writes. The script
first checks that its numbers reproduce results/progress/*/results.json at the reports'
lambdas and fails loudly if they do not.
"""

from __future__ import annotations

import argparse
import glob
import json
import math
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
from statistics import mean, median

from . import pomdp, progress
from .baselines import Policy, baselines
from .evaluate import Episode, _rows, evaluate, rollout

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "results" / "cost_frontier"
PROGRESS = REPO / "results" / "progress"
# Supplements are not stored in results/progress/*/results.json; the nov25 dev set used
# the restart_full arm runs (docs/HANDOFF_NOV20.md). check_against_reports() verifies it.
SUPPLEMENTS = {"runs/stage2-issues/stage2-issues-*": "runs/stage2-restart-full"}
DATASETS = ("nov25-dev", "nov25-heldout", "swepro-hard", "swepro-hard2", "swepro-heldout")
REPORT_LAMBDAS = (0.0, 1.0, 3.0, 10.0)
POMDP_LAMBDAS = (0.0, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0, 1000.0)
TOL = 1e-9

# --- data ----------------------------------------------------------------------------


def _dirs(pattern: str) -> list[Path]:
    """Run directories as policies.progress.run selects them."""
    return [Path(p) for p in sorted(glob.glob(str(REPO / pattern)))
            if ".partial-" not in p and (Path(p) / "summary.json").exists()]


def dataset_spec(name: str) -> dict:
    """The run globs a progress report states: train == test for leave-one-task-out."""
    r = json.loads((PROGRESS / name / "results.json").read_text())
    return {"name": name, "train": r["runs"], "test": r["test"] or r["runs"], "loto": r["test"] is None,
            "title": (PROGRESS / name / "REPORT.md").read_text().splitlines()[0].lstrip("# ").strip()}


_CACHE: dict = {}


def load(pattern: str, supplements: bool = True):
    """(episodes, actions, points by episode id), one episode per task (checked)."""
    key = (pattern, supplements)
    if key not in _CACHE:
        sup = SUPPLEMENTS.get(pattern) if supplements else None
        eps, actions = pomdp.load_episodes(_dirs(pattern), REPO / sup if sup else None)
        tasks = Counter(e.task_id for e in eps)
        if not eps or max(tasks.values()) > 1:
            raise ValueError(f"{pattern}: expected one episode per task, got {dict(tasks)}")
        _CACHE[key] = (eps, actions, {id(e): progress.points(e) for e in eps})
    return _CACHE[key]


class Plan(Policy):
    """Continue until decision point `label`, then take `action` (as pomdp.oracle does)."""
    name = "plan"

    def __init__(self, label, action):
        self.label, self.action = label, action

    def act(self, obs):
        return self.action if obs.label == self.label else "continue"


def candidates(ep: Episode, actions) -> list[dict]:
    """Every one-recovery-choice outcome of an episode, in pomdp.oracle's order."""
    out = []
    for i, cp in enumerate(ep.checkpoints):
        last = i + 1 == len(ep.checkpoints)
        for a in actions:
            if (a == "continue" and not last) or (cp["label"], a) not in ep.outcomes:
                continue
            r = rollout(Plan(cp["label"], a), ep)
            out.append({"i": i, "label": cp["label"], "action": a, "s": r["success_fixed"], "c": r["cost_usd"],
                        "tokens": r["tokens"]})
    return out


def oracle_at(cands: list[list[dict]], lam: float) -> tuple[float, float, Counter]:
    """pomdp.oracle on precomputed candidates: max (reward, -cost), first wins ties."""
    picks = [max(cs, key=lambda x: (x["s"] - lam * x["c"], -x["c"])) for cs in cands]
    return (mean(p["s"] for p in picks), mean(p["c"] for p in picks),
            Counter(f"{p['action']}@{p['label']}" for p in picks))


def oracle_frontier(cands: list[list[dict]]) -> list[dict]:
    """The oracle at lambda = 0, at every breakpoint where an episode's choice can change,
    between breakpoints, and past the last one. Returns the distinct (success, cost) points."""
    brk = set()
    for cs in cands:
        for a in cs:
            for b in cs:
                if a["c"] > b["c"] and a["s"] > b["s"]:
                    brk.add((a["s"] - b["s"]) / (a["c"] - b["c"]))
    brk = sorted(brk)
    edges = [0.0] + brk
    lams = edges + [(x + y) / 2 for x, y in zip(edges, edges[1:])] + ([brk[-1] * 2] if brk else [1e6])
    pts = {}
    for lam in sorted(set(lams)):
        s, c, _ = oracle_at(cands, lam)
        k = (round(s, 9), round(c, 9))
        if k not in pts:
            pts[k] = {"lambda_min": lam, "success": s, "cost_usd": c}
        pts[k]["lambda_max"] = lam
    return sorted(pts.values(), key=lambda p: p["cost_usd"])


# --- policies on the frontier ----------------------------------------------------------


def fitted(spec: dict, lambdas) -> dict:
    """pomdp-exact/qmdp and progress-exact/qmdp at each lambda, as their reports evaluate them.
    Each entry is the evaluator's result ({"summary", "per_task", ...})."""
    tr_eps, actions, tr_pts = load(spec["train"])
    out = defaultdict(dict)
    if spec["loto"]:
        for lam in lambdas:
            for m in ("exact", "qmdp"):
                out[f"pomdp-{m}"][str(lam)] = pomdp.loto(tr_eps, actions, lam, m, lambdas)
                out[f"progress-{m}"][str(lam)] = progress.loto(tr_eps, tr_pts, actions, lam, m, lambdas)
        return out
    te_eps = [Episode.load(d) for d in _dirs(spec["test"])]     # as progress.run loads --test
    te_pts = {id(e): progress.points(e) for e in te_eps}
    old = pomdp.fit(tr_eps, actions)
    new = progress.fit([p for e in tr_eps for p in tr_pts[id(e)]], actions)
    for lam in lambdas:
        for m in ("exact", "qmdp"):
            out[f"pomdp-{m}"][str(lam)] = evaluate([pomdp.BeliefPolicy(old, lam, m)], te_eps, lambdas)[f"pomdp-{m}"]
            out[f"progress-{m}"][str(lam)] = progress._play(new, te_eps, te_pts, lam, m, lambdas)
    return out


# --- reward at the lambdas where cost matters (Nov 30) ----------------------------------

# Tasks cost $0.01-0.03, so lambda x cost is small below lambda ~ 10; the oracle's choices
# first change at lambda ~ 7.8 (swepro-hard2) to 25-42 (the other sets).
TABLE_LAMBDAS = (0.0, 10.0, 30.0, 100.0, 300.0)
TABLE_BASELINES = ("always-continue", "accept-submit", "stop-on-submit-and-visible-pass")
TABLE_POMDPS = ("pomdp-exact", "progress-exact", "pomdp-qmdp", "progress-qmdp")


def _reward(s: dict, lam: float) -> float:
    return s["success_fixed"] - lam * s["cost_usd"]


def lambda_table(base: dict, fit_res: dict, oracle_res: dict) -> dict:
    """Reward of the named baselines, the oracle and the POMDPs at TABLE_LAMBDAS, with the
    paired 95% interval (tasks resampled, pomdp.paired_bootstrap) of each POMDP minus the
    best baseline at that lambda. The best baseline is chosen as policies.progress.run does
    (max reward over every baseline; ties go to the earlier one in policies.baselines)."""
    out = {}
    for lam in TABLE_LAMBDAS:
        L = str(lam)
        best = max(base, key=lambda n: _reward(base[n]["summary"], lam))
        row = {"best_baseline": best, "best_baseline_reward": _reward(base[best]["summary"], lam),
               "baselines": {n: _reward(base[n]["summary"], lam) for n in TABLE_BASELINES},
               "oracle": _reward(oracle_res[L], lam)}
        for k in TABLE_POMDPS:
            r = fit_res[k][L]
            row[k] = {"reward": _reward(r["summary"], lam), "success_fixed": r["summary"]["success_fixed"],
                      "cost_usd": r["summary"]["cost_usd"],
                      "vs_best_baseline": pomdp.paired_bootstrap(r["per_task"], base[best]["per_task"], lam)}
        out[L] = row
    return out


# --- stopper -------------------------------------------------------------------------

SUB = ("any", "yes")
VIS = ("any", "pass", "pass_or_no_tests")
CHK = ("any", "passed", "not_failed")
MOM = ("any", "not_looping", "idle")
WHERE = ("any", "last_only")


def rule_family() -> list[tuple]:
    """All conjunctions of run-time signals, simplest first; None = never stop (always-continue)."""
    rules = sorted(product(SUB, VIS, CHK, MOM, WHERE), key=lambda r: sum(v != "any" for v in r))
    return [None] + rules


def rule_name(r) -> str:
    if r is None:
        return "never stop (always-continue)"
    parts = [f"{k}={v}" for k, v in zip(("submitted", "visible", "check", "momentum", "where"), r) if v != "any"]
    return "stop if " + (" & ".join(parts) if parts else "at first decision point")


def holds(r, o: dict, last: bool) -> bool:
    sub, vis, chk, mom, where = r
    return ((sub == "any" or o["submitted"])
            and (vis == "any" or o["visible"] is True or (vis == "pass_or_no_tests" and o["visible"] == "no_tests"))
            and (chk == "any" or o["check"] == "passed" or (chk == "not_failed" and o["check"] != "failed"))
            and (mom == "any" or (mom == "idle" and o["momentum"] == "idle")
                 or (mom == "not_looping" and o["momentum"] != "looping"))
            and (where == "any" or last))


def episode_table(ep: Episode, actions, pts) -> dict:
    """What the stopper analysis needs from one episode."""
    cands = candidates(ep, actions)
    stop = {c["i"]: c for c in cands if c["action"] == "stop"}
    ac = next(c for c in cands if c["action"] == "continue")
    sig = [{**p.obs, "last": pomdp.is_last(ep.observation(i, ()))} for i, p in enumerate(pts)]
    return {"task": ep.task_id, "cands": cands, "stop": stop, "ac": ac, "sig": sig}


def play_rule(r, t: dict) -> dict:
    if r is not None:
        for i, o in enumerate(t["sig"]):
            if holds(r, o, o["last"]):
                return t["stop"][i]
    return t["ac"]


def rule_stats(r, tables) -> tuple[float, float]:
    picks = [play_rule(r, t) for t in tables]
    return mean(p["s"] for p in picks), mean(p["c"] for p in picks)


def choose_rule(tables, rules) -> tuple:
    """Cheapest rule whose mean success is at least always-continue's on these tasks."""
    s_ac = mean(t["ac"]["s"] for t in tables)
    scored = [(r, *rule_stats(r, tables)) for r in rules]
    ok = [x for x in scored if x[1] >= s_ac - TOL]
    return min(ok, key=lambda x: (x[2], -x[1]))[0]     # min() keeps the first (simplest) on ties


def stopper(spec: dict) -> dict:
    rules = rule_family()
    te = tables_for(spec["test"], spec["train"] if not spec["loto"] else None)
    if spec["loto"]:
        picks, chosen = [], Counter()
        for k, t in enumerate(te):
            r = choose_rule(te[:k] + te[k + 1:], rules)
            chosen[rule_name(r)] += 1
            picks.append(play_rule(r, t))
        mode = "leave-one-task-out"
    else:
        tr = tables_for(spec["train"], None)
        r = choose_rule(tr, rules)
        chosen = Counter({rule_name(r): len(te)})
        picks = [play_rule(r, t) for t in te]
        mode = f"chosen on all of `{spec['train']}`, played here"
    s_ac, c_ac = mean(t["ac"]["s"] for t in te), mean(t["ac"]["c"] for t in te)
    in_r = choose_rule(te, rules)     # in-sample, optimistic; reported only for comparison
    s_in, c_in = rule_stats(in_r, te)

    def eq_oracle(stop_only: bool):
        """Per task, the cheapest choice with success >= always-continue's on that task."""
        ch = []
        for t in te:
            pool = (list(t["stop"].values()) + [t["ac"]]) if stop_only else t["cands"]
            ch.append(min((c for c in pool if c["s"] >= t["ac"]["s"] - TOL), key=lambda c: c["c"]))
        return {"success": mean(c["s"] for c in ch), "cost_usd": mean(c["c"] for c in ch)}

    agent_stop = (("yes", "any", "any", "any", "any"))
    s_sub, c_sub = rule_stats(agent_stop, te)
    s_sv, c_sv = rule_stats(("yes", "pass", "any", "any", "any"), te)
    res = {"mode": mode, "rules_in_family": len(rules), "chosen": dict(chosen),
           "crossfit": {"success": mean(p["s"] for p in picks), "cost_usd": mean(p["c"] for p in picks)},
           "always_continue": {"success": s_ac, "cost_usd": c_ac},
           "stop_on_agent_submit": {"success": s_sub, "cost_usd": c_sub},
           "stop_on_submit_and_visible_pass": {"success": s_sv, "cost_usd": c_sv},
           "in_sample_best": {"rule": rule_name(in_r), "success": s_in, "cost_usd": c_in},
           "oracle_stop_only_equal_success": eq_oracle(True),
           "oracle_any_action_equal_success": eq_oracle(False)}
    for k in ("crossfit", "stop_on_agent_submit", "stop_on_submit_and_visible_pass", "in_sample_best"):
        for o in ("oracle_stop_only_equal_success", "oracle_any_action_equal_success"):
            gap = c_ac - res[o]["cost_usd"]
            res[k][f"captured_of_{o}"] = (c_ac - res[k]["cost_usd"]) / gap if gap > TOL else None
    return res


def tables_for(test_pattern: str, train_pattern: str | None) -> list[dict]:
    if train_pattern is None:
        eps, actions, pts = load(test_pattern)
        return [episode_table(e, actions, pts[id(e)]) for e in eps]
    _, actions, _ = load(train_pattern)
    eps = [Episode.load(d) for d in _dirs(test_pattern)]
    return [episode_table(e, actions, progress.points(e)) for e in eps]


# --- termination lag -----------------------------------------------------------------


def termination_lag(spec: dict) -> dict:
    if spec["loto"]:
        eps, actions, _ = load(spec["test"])
    else:
        eps, actions = [Episode.load(d) for d in _dirs(spec["test"])], load(spec["train"])[1]
    n, per = len(eps), []
    undo = {"continue": Counter(), "reset_context": Counter()}
    for ep in eps:
        rows = {(r["decision_point"], r["action"], r["repeat"]): r for r in _rows(ep.run_dir)}
        cps = ep.checkpoints
        done = [bool(ep.outcomes[(c["label"], "stop")][0].success_fixed) for c in cps]
        cands = candidates(ep, actions)
        ac = next(c for c in cands if c["action"] == "continue")
        last = cps[-1]
        cont_rows = [r for (lab, a, _), r in rows.items() if lab == last["label"] and a == "continue"]
        ac_steps = last["step"] + mean(r["steps_taken"] for r in cont_rows)
        for i, c in enumerate(cps):
            if not done[i]:
                continue
            for a in undo:
                for o in ep.outcomes.get((c["label"], a), []):
                    kind = "after_submit" if c.get("submitted") else "not_submitted"
                    undo[a][f"{kind}_samples"] += 1
                    undo[a][f"{kind}_not_solved"] += not o.success_fixed
                if a == "continue":
                    reps = ep.outcomes[(c["label"], a)]
                    undo[a]["points"] += 1
                    undo[a]["points_any_not_solved"] += any(not o.success_fixed for o in reps)
        rec = {"task": ep.task_id, "labels": [c["label"] for c in cps], "done": done,
               "ac_success": ac["s"], "ac_cost": ac["c"], "ac_steps": ac_steps}
        if any(done):
            f = done.index(True)
            pre = sum(e["cost_usd"] for e in ep.base_entries if e["step"] <= cps[f]["step"])
            pre_last = sum(e["cost_usd"] for e in ep.base_entries if e["step"] <= last["step"])
            rec.update(first_done=cps[f]["label"], first_done_index=f, first_done_kind=cps[f].get("kind", "fixed"),
                       post_cost=ac["c"] - pre, post_cost_base=pre_last - pre, post_cost_final_branch=ac["c"] - pre_last,
                       last_submitted=bool(last.get("submitted")),
                       post_steps=ac_steps - cps[f]["step"], post_step_share=(ac_steps - cps[f]["step"]) / ac_steps)
            # the agent's own run: it ends at its submit; the nudged branch after a submit is left out
            own = ac_steps if not last.get("submitted") else last["step"]
            rec.update(own_steps=own, own_post_step_share=(own - cps[f]["step"]) / own)
        per.append(rec)
    d = [r for r in per if "first_done" in r]
    tot = sum(r["ac_cost"] for r in per)
    sub_final = sum(r["post_cost_final_branch"] for r in d if r["last_submitted"])
    return {
        "tasks": n,
        "done_at_first_point": sum(r["done"][0] for r in per),
        "done_at_any_point": len(d),
        "done_at_last_point": sum(r["done"][-1] for r in per),
        "first_done_kind": dict(Counter(r["first_done_kind"] for r in d)),
        "done_at_first_point_but_continued_to_a_later_point": sum(r["done"][0] and len(r["done"]) > 1 for r in per),
        "ac_cost_per_task": tot / n,
        "post_done_cost_per_task": sum(r["post_cost"] for r in d) / n,
        "post_done_share_of_all_ac_spend": sum(r["post_cost"] for r in d) / tot,
        "post_done_share_within_done_tasks": sum(r["post_cost"] for r in d) / sum(r["ac_cost"] for r in d) if d else None,
        "post_done_cost_split_per_task": {
            "base_trajectory_between_points": sum(r["post_cost_base"] for r in d) / n,
            "final_branch_after_unsubmitted_last_point": sum(r["post_cost_final_branch"] for r in d if not r["last_submitted"]) / n,
            "final_branch_after_agent_submitted": sub_final / n},
        "post_done_step_share_median": median(r["post_step_share"] for r in d) if d else None,
        "post_done_step_share_iqr": _iqr([r["post_step_share"] for r in d]),
        "own_run_post_done_step_share_median": median(r["own_post_step_share"] for r in d) if d else None,
        "own_run_post_done_step_share_iqr": _iqr([r["own_post_step_share"] for r in d]),
        "own_run_post_done_cost_share_of_all_ac_spend": sum(r["post_cost_base"] + (0 if r["last_submitted"] else r["post_cost_final_branch"]) for r in d) / tot,
        "ac_success_on_done_tasks": mean(r["ac_success"] for r in d) if d else None,
        "undo": {a: dict(c) for a, c in undo.items()},
        "per_task": per,
    }


def _iqr(v):
    if len(v) < 2:
        return None
    v = sorted(v)
    q = lambda p: v[min(len(v) - 1, int(round(p * (len(v) - 1))))]
    return [q(0.25), q(0.75)]


# --- consistency check ---------------------------------------------------------------


def check_against_reports(name: str, res: dict) -> list[str]:
    """Fail loudly if any number this script recomputes differs from results/progress."""
    full = json.loads((PROGRESS / name / "results.json").read_text())
    rep, errs = full["sweep"], []
    if full["test"] is None:    # "done" at the first decision point = the report's state count
        want = full["state_counts"]["first"].get("done", 0)
        if res["termination_lag"]["done_at_first_point"] != want:
            errs.append(f"{name}: done at first point {res['termination_lag']['done_at_first_point']} != report {want}")
    for lam in REPORT_LAMBDAS:
        L, row = str(lam), rep[str(lam)]
        mine = {"oracle": res["oracle_at_report_lambdas"][L], "old-pomdp-exact": res["fitted"]["pomdp-exact"][L],
                "progress-exact": res["fitted"]["progress-exact"][L], "progress-qmdp": res["fitted"]["progress-qmdp"][L]}
        theirs = {"oracle": row["oracle"], "old-pomdp-exact": row["old-pomdp-exact"]["summary"],
                  "progress-exact": row["progress-exact"]["summary"], "progress-qmdp": row["progress-qmdp"]["summary"]}
        for b, s in row["baselines"].items():
            mine[b], theirs[b] = res["baselines"][b], s
        for k in theirs:
            for m in ("success_fixed", "cost_usd"):
                if not math.isclose(mine[k][m], theirs[k][m], rel_tol=1e-9, abs_tol=1e-12):
                    errs.append(f"{name} lambda={lam} {k} {m}: {mine[k][m]} != report {theirs[k][m]}")
    # the lambda table: best baseline and progress-exact's paired interval as the progress report has them
    for L, t in res["lambda_table"].items():
        if L not in rep:
            errs.append(f"{name}: results/progress has no lambda {L}; regenerate it with --lambdas incl. {L}")
            continue
        row = rep[L]
        if t["best_baseline"] != row["best_baseline"]:
            errs.append(f"{name} lambda={L}: best baseline {t['best_baseline']} != report {row['best_baseline']}")
        for k in ("progress-exact", "progress-qmdp"):
            if not all(math.isclose(a, b, abs_tol=1e-12) for a, b in zip(t[k]["vs_best_baseline"], row[k]["vs_best_baseline"])):
                errs.append(f"{name} lambda={L} {k}: interval {t[k]['vs_best_baseline']} != report {row[k]['vs_best_baseline']}")
        if not math.isclose(t["oracle"], row["oracle"]["reward"][L], abs_tol=1e-12):
            errs.append(f"{name} lambda={L}: oracle reward {t['oracle']} != report {row['oracle']['reward'][L]}")
    return errs


# --- driver --------------------------------------------------------------------------


def run_dataset(name: str, lambdas=POMDP_LAMBDAS) -> dict:
    spec = dataset_spec(name)
    _, actions, _ = load(spec["train"])
    eps = load(spec["test"])[0] if spec["loto"] else [Episode.load(d) for d in _dirs(spec["test"])]
    extra = [a for a in actions if a in pomdp.EXTRA_ACTIONS]
    base = evaluate(baselines(extra_actions=extra), eps, lambdas)
    cands = [candidates(e, actions) for e in eps]
    res = {"spec": spec, "tasks": len(eps), "actions": list(actions),
           "baselines": {n: {k: r["summary"][k] for k in ("success_fixed", "cost_usd", "tokens")} | {"choices": r["choices"]}
                         for n, r in base.items()},
           "fitted": fitted(spec, lambdas),
           "oracle_at_report_lambdas": {}, "oracle_frontier": oracle_frontier(cands)}
    for lam in sorted(set(lambdas) | set(REPORT_LAMBDAS)):
        s, c, ch = oracle_at(cands, lam)
        ref = pomdp.oracle(eps, lam, actions)["summary"]      # the oracle as the reports compute it
        if not (math.isclose(s, ref["success_fixed"]) and math.isclose(c, ref["cost_usd"])):
            raise AssertionError(f"{name}: fast oracle differs from pomdp.oracle at lambda={lam}")
        res["oracle_at_report_lambdas"][str(lam)] = {"success_fixed": s, "cost_usd": c, "choices": dict(ch)}
    res["lambda_table"] = lambda_table(base, res["fitted"], res["oracle_at_report_lambdas"])
    res["fitted"] = {k: {L: {m: v["summary"][m] for m in ("success_fixed", "cost_usd")} for L, v in d.items()}
                     for k, d in res["fitted"].items()}
    res["stopper"] = stopper(spec)
    res["termination_lag"] = termination_lag(spec)
    # the stopper's agent-submit/visible rules must match the baseline evaluator
    sv = res["stopper"]["stop_on_submit_and_visible_pass"]
    b = res["baselines"]["stop-on-submit-and-visible-pass"]
    if not (math.isclose(sv["success"], b["success_fixed"]) and math.isclose(sv["cost_usd"], b["cost_usd"])):
        raise AssertionError(f"{name}: stopper rule replay differs from the stop-on-submit-and-visible-pass baseline")
    # accept-submit = the "stop on agent submit" rule, except that it also stops at early exits
    res["early_exit_points"] = sum(c.get("kind") == "early_exit" for e in eps for c in e.checkpoints)
    sa, b = res["stopper"]["stop_on_agent_submit"], res["baselines"]["accept-submit"]
    same = math.isclose(sa["success"], b["success_fixed"]) and math.isclose(sa["cost_usd"], b["cost_usd"])
    if res["early_exit_points"] == 0 and not same:
        raise AssertionError(f"{name}: accept-submit differs from the stop-on-agent-submit rule with no early exits")
    return res


# --- figure --------------------------------------------------------------------------

LIGHT = {"surface": "#ffffff", "text": "#191919", "text2": "#666666", "grid": "#e6e6e6",
         "oracle": "#257de0", "pomdp": "#f47230", "progress": "#00b894", "point": "#8c8c8c"}
FIG_POLICIES = {"always-continue": ("always-continue", "o"), "fixed-stop": ("always stop at 1st point", "v"),
                "fixed-reset_context": ("fixed reset_context", "D"), "fixed-rollback": ("fixed rollback", "<"),
                "fixed-restart": ("fixed restart", ">"), "fixed-restart_full": ("fixed restart_full", "^"),
                "stop-on-submit-and-visible-pass": ("stop on submit & visible pass", "P")}


def figure(res: dict, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    C = LIGHT
    fig, ax = plt.subplots(figsize=(7.2, 6.4), dpi=200)
    fig.patch.set_facecolor(C["surface"])
    ax.set_facecolor(C["surface"])
    fr = res["oracle_frontier"]
    ax.plot([p["cost_usd"] for p in fr], [p["success"] for p in fr], color=C["oracle"], lw=2, marker="o", ms=3,
            label="oracle (held-out results; all lambda)", zorder=3)
    for key, col, lab in (("pomdp-exact", C["pomdp"], "POMDP (exact)"), ("progress-exact", C["progress"], "progress POMDP (exact)")):
        d = res["fitted"][key]
        xs, ys = [d[L]["cost_usd"] for L in d], [d[L]["success_fixed"] for L in d]
        ax.plot(xs, ys, color=col, lw=1.2, ls="-", marker="o", ms=5, mec=C["surface"], mew=1,
                label=f"{lab}, lambda {', '.join(f'{float(L):g}' for L in d)}", zorder=4)
    for n, (short, mk) in FIG_POLICIES.items():
        b = res["baselines"].get(n)
        if b:
            ax.plot(b["cost_usd"], b["success_fixed"], mk, color=C["point"] if n != "always-continue" else C["text"],
                    ms=8, mec=C["surface"], mew=1, zorder=5.5 if n == "always-continue" else 5, label=short)
    st = res["stopper"]["crossfit"]
    ax.plot(st["cost_usd"], st["success"], "*", color=C["text"], ms=13, mec=C["surface"], mew=1.5, zorder=6,
            label=f"simple stopper ({'LOTO' if res['spec']['loto'] else 'chosen on dev'})")
    so = res["stopper"]["oracle_stop_only_equal_success"]
    ax.plot(so["cost_usd"], so["success"], "s", mfc="none", mec=C["oracle"], mew=1.8, ms=8, zorder=6,
            label="stop-only oracle at always-continue's success (per task)")
    ax.set_xlabel("mean cost per task (USD)", color=C["text"])
    ax.set_ylabel("mean held-out success", color=C["text"])
    ax.set_title(f"{res['spec']['name']}: success vs. cost ({res['tasks']} tasks)", color=C["text"], fontsize=11, loc="left")
    ax.grid(color=C["grid"], lw=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(C["text2"])
    ax.tick_params(colors=C["text2"], labelsize=8)
    ax.set_xlim(left=0)
    ax.set_ylim(-0.03, 1.03)
    ax.legend(fontsize=7, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, labelcolor=C["text"])
    fig.tight_layout()
    fig.savefig(path, facecolor=C["surface"])
    plt.close(fig)


# --- report --------------------------------------------------------------------------


def _pct(x):
    return "n/a" if x is None else f"{100 * x:.0f}%"


def write_report(all_res: dict, out: Path) -> None:
    L = ["# Cost-success frontier, termination lag and a simple stopper", "",
         "AI-generated report (Claude), written by `python -m policies.cost_frontier` from committed run data only. "
         "No model calls. Numbers only come from `results.json`; the script checks that its always-continue, "
         "oracle, POMDP and progress-POMDP numbers reproduce `results/progress/*/results.json` at lambda 0, 1, 3, 10.", "",
         "## Units of lambda", "",
         "Reward per task = held-out success (0 to 1, the mean over a branch's repeats) - lambda x cost in USD per task. "
         "So lambda is in success per dollar: one unit of lambda makes $1 of spend per task as costly as one whole "
         "solved task. A policy at lambda prefers a more expensive option only if it buys more than lambda x (extra $) "
         "of success, i.e. it pays at most $1/lambda per additional expected solve (lambda 1: $1; lambda 10: $0.10; "
         "lambda 100: $0.01).", "",
         "| dataset | tasks | always-continue $/task | lambda x that cost at lambda 1 / 10 / 100 | oracle: first / last lambda where its choice changes |",
         "|---|---:|---:|---|---|"]
    for n, r in all_res.items():
        c = r["baselines"]["always-continue"]["cost_usd"]
        fr = r["oracle_frontier"]
        ch = sorted(p["lambda_min"] for p in fr if p["lambda_min"] > 0)
        L.append(f"| {n} | {r['tasks']} | {c:.4f} | {c:.3f} / {10 * c:.3f} / {100 * c:.2f} | "
                 + (f"{ch[0]:.3g} / {ch[-1]:.3g} |" if ch else "never |"))
    L += ["", "## 1. Frontier (success vs. $ per task)", "",
          "Baselines as `policies.baselines` defines them; `fixed-X` takes X at the first decision point "
          "(`fixed-stop` = always stop at the first decision point). POMDP and progress POMDP are evaluated as in "
          "`policies/pomdp.py` / `policies/progress.py`: leave-one-task-out on the dev sets, fitted on the dev set "
          "and played on the held-out sets. The oracle uses held-out results (an upper bound, not a policy); its "
          "frontier is traced at every lambda where any task's choice changes.", ""]
    for n, r in all_res.items():
        sp = r["spec"]
        L += [f"### {n}: {sp['title']}", "",
              f"Runs `{sp['test']}`" + ("" if sp["loto"] else f", fitted on `{sp['train']}`") +
              f". {r['tasks']} tasks. Figure: `fig_{n}.png`.", "",
              "| policy | success | $ / task |", "|---|---:|---:|"]
        for b, s in r["baselines"].items():
            L.append(f"| {b} | {s['success_fixed']:.3f} | {s['cost_usd']:.4f} |")
        for k, d in r["fitted"].items():
            for lam, s in d.items():
                L.append(f"| {k} ({'LOTO' if sp['loto'] else 'dev-fit'}, lambda {float(lam):g}) | "
                         f"{s['success_fixed']:.3f} | {s['cost_usd']:.4f} |")
        for lam, s in r["oracle_at_report_lambdas"].items():
            L.append(f"| oracle, lambda {float(lam):g} | {s['success_fixed']:.3f} | {s['cost_usd']:.4f} |")
        st = r["stopper"]["crossfit"]
        L.append(f"| simple stopper ({r['stopper']['mode']}) | {st['success']:.3f} | {st['cost_usd']:.4f} |")
        L += ["", f"Oracle frontier ({len(r['oracle_frontier'])} distinct points; lambda = the sampled range giving each point): " +
              "; ".join(f"lambda {p['lambda_min']:.3g}-{p['lambda_max']:.3g}: {p['success']:.3f} @ ${p['cost_usd']:.4f}"
                        for p in r["oracle_frontier"]), ""]
    L += ["## 2. Termination lag in our data", "",
          "\"Done\" at a decision point = stopping there passes the held-out tests (the progress POMDP's `done` state). "
          "Post-done spend = always-continue's cost minus the base trajectory's cost up to the first done decision "
          "point; it is split into base trajectory between decision points (the agent kept working on its own), the "
          "final continue branch after an unsubmitted last point (the agent had not stopped), and the final continue "
          "branch after the agent had submitted (the harness's `continue_after_submit` nudge, not the agent's own "
          "choice). Decision points are only at steps 10, 20 and the agent's submit/exit, so the first done point is "
          "at or after the true first solved step: these are lower bounds on post-solution spend.", "",
          "| dataset | tasks | done at 1st point | done at any point | AC $/task | post-done $/task | share of all AC $ | "
          "share within done tasks | of which: base / final after unsubmitted / final after submit ($/task) | "
          "median post-done step share [IQR] | same, agent's own run (no post-submit nudge) | own-run post-done $ share of all AC $ |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---:|"]
    for n, r in all_res.items():
        t = r["termination_lag"]
        sp = t["post_done_cost_split_per_task"]
        iqr, iqr2 = t["post_done_step_share_iqr"], t["own_run_post_done_step_share_iqr"]
        L.append(f"| {n} | {t['tasks']} | {t['done_at_first_point']} | {t['done_at_any_point']} | {t['ac_cost_per_task']:.4f} | "
                 f"{t['post_done_cost_per_task']:.4f} | {_pct(t['post_done_share_of_all_ac_spend'])} | "
                 f"{_pct(t['post_done_share_within_done_tasks'])} | {sp['base_trajectory_between_points']:.4f} / "
                 f"{sp['final_branch_after_unsubmitted_last_point']:.4f} / {sp['final_branch_after_agent_submitted']:.4f} | "
                 f"{_pct(t['post_done_step_share_median'])}" + (f" [{_pct(iqr[0])}, {_pct(iqr[1])}]" if iqr else "") + " | "
                 f"{_pct(t['own_run_post_done_step_share_median'])}" + (f" [{_pct(iqr2[0])}, {_pct(iqr2[1])}]" if iqr2 else "") + " | "
                 f"{_pct(t['own_run_post_done_cost_share_of_all_ac_spend'])} |")
    L += ["", "First done decision point by kind (fixed = step 10/20, early_submit = the agent's own submit): " +
          "; ".join(f"{n}: {r['termination_lag']['first_done_kind']}" for n, r in all_res.items()) + ".", "",
          "### Continuing from a done decision point (the fix undone)", "",
          "Every recorded repeat of the action from a done decision point; \"not solved\" = held-out tests fail at "
          "the end of the branch. Continue at a non-last point includes the base segment (repeat 0).", "",
          "| dataset | action | samples after agent submit (not solved) | samples, not submitted (not solved) | "
          "done points with any unsolved continue | AC success on tasks done at some point |",
          "|---|---|---:|---:|---:|---:|"]
    for n, r in all_res.items():
        t = r["termination_lag"]
        for a, u in t["undo"].items():
            L.append(f"| {n} | {a} | {u.get('after_submit_samples', 0)} ({u.get('after_submit_not_solved', 0)}) | "
                     f"{u.get('not_submitted_samples', 0)} ({u.get('not_submitted_not_solved', 0)}) | "
                     + (f"{u.get('points_any_not_solved', 0)} of {u.get('points', 0)}" if a == "continue" else "-") + " | "
                     + (f"{t['ac_success_on_done_tasks']:.3f}" if a == "continue" and t["ac_success_on_done_tasks"] is not None else "-") + " |")
    L += ["", "Comparison (qualitative): the task brief summarizes arXiv 2611.14960 (\"Termination Lag\") as finding a "
          "median 35-60% of successful-run steps after the solution; that figure was not checked against the paper "
          "here. Our step share above is measured on a much coarser grid (at most two scheduled points plus the "
          "submit) and includes the harness's post-submit continuation, so the two are not directly comparable.", "",
          "## 3. Would a simple stopper capture it?", "",
          f"Rule family ({next(iter(all_res.values()))['stopper']['rules_in_family']} rules incl. never-stop): stop at "
          "the first decision point where every chosen condition holds, else always-continue. Conditions use only "
          "run-time signals from `policies/progress.py` and `policies/baselines.py`: submitted; visible tests pass "
          "(or the task has none); the agent's last test/build command passed (or did not fail); momentum not "
          "looping / idle; only at the last decision point. Selection: the cheapest rule whose mean success on the "
          "training tasks is at least always-continue's there (ties: the simplest). Training tasks = the other tasks "
          "(leave-one-task-out) on dev sets; the whole dev set for the held-out sets.", "",
          "Captured = (AC cost - rule cost) / (AC cost - oracle cost), where the oracle is the per-task cheapest "
          "choice with success at least always-continue's on that task: stop-only (stop at some decision point, or "
          "continue) and any action.", "",
          "| dataset | AC success / $ | stopper (cross-fit) success / $ | captured of stop-only / any-action oracle | "
          "stop-only oracle success / $ | any-action oracle success / $ | stop on agent submit success / $ (captured stop-only) | "
          "in-sample best rule (optimistic) |",
          "|---|---|---|---|---|---|---|---|"]
    for n, r in all_res.items():
        s = r["stopper"]
        f = lambda d: f"{d['success']:.3f} / {d['cost_usd']:.4f}"
        L.append(f"| {n} | {f(s['always_continue'])} | {f(s['crossfit'])} | "
                 f"{_pct(s['crossfit']['captured_of_oracle_stop_only_equal_success'])} / "
                 f"{_pct(s['crossfit']['captured_of_oracle_any_action_equal_success'])} | "
                 f"{f(s['oracle_stop_only_equal_success'])} | {f(s['oracle_any_action_equal_success'])} | "
                 f"{f(s['stop_on_agent_submit'])} ({_pct(s['stop_on_agent_submit']['captured_of_oracle_stop_only_equal_success'])}) | "
                 f"{s['in_sample_best']['rule']}: {f(s['in_sample_best'])} |")
    L += ["", "Rules chosen across folds:", ""]
    for n, r in all_res.items():
        L.append(f"- {n} ({r['stopper']['mode']}): " + "; ".join(f"{k} x{v}" for k, v in sorted(r["stopper"]["chosen"].items(), key=lambda x: -x[1])))
    L += ["", "## 4. Reward where cost matters (lambda 0, 10, 30, 100, 300)", "",
          "Reward = success - lambda x $ per task. At lambda a policy pays at most $1/lambda per extra expected solve "
          "(lambda 30: $0.033; 100: $0.01; 300: $0.0033), against $0.01-0.03 per task. `accept-submit` is the plain "
          "agent: it stops at the agent's own submit (and at an early exit), and continues at steps 10/20. "
          "POMDP = the status-update POMDP (`policies/pomdp.py`), progress = the progress-state POMDP "
          "(`policies/progress.py`), both exact, evaluated as in section 1. Brackets: paired 95% bootstrap interval "
          "of the POMDP's reward minus the best baseline's at that lambda (tasks resampled, 2,000 draws, seed 238; "
          "the best baseline is the highest-reward policy in `policies.baselines`, as in the progress reports). "
          "The oracle uses held-out results (upper bound).", "",
          "| dataset | lambda | always-continue | accept-submit | stop-on-submit-and-visible-pass | best baseline | "
          "POMDP (exact) [vs best] | progress (exact) [vs best] | oracle |",
          "|---|---:|---:|---:|---:|---|---|---|---:|"]
    for n, r in all_res.items():
        for lam, t in r["lambda_table"].items():
            b = t["baselines"]
            pp = lambda k: (f"{t[k]['reward']:.3f} [{t[k]['vs_best_baseline'][0]:+.3f}, "
                            f"{t[k]['vs_best_baseline'][1]:+.3f}]")
            L.append(f"| {n} | {float(lam):g} | {b['always-continue']:.3f} | {b['accept-submit']:.3f} | "
                     f"{b['stop-on-submit-and-visible-pass']:.3f} | {t['best_baseline']} {t['best_baseline_reward']:.3f} | "
                     f"{pp('pomdp-exact')} | {pp('progress-exact')} | {t['oracle']:.3f} |")
    pos = [f"{n} lambda {float(lam):g} {k}" for n, r in all_res.items() for lam, t in r["lambda_table"].items()
           for k in TABLE_POMDPS if t[k]["vs_best_baseline"][0] > 0]
    L += ["", "POMDP rows whose whole interval vs. the best baseline is above 0 (exact and QMDP, all datasets): "
          + ("; ".join(pos) if pos else "none") + ". QMDP rewards and intervals are in `results.json` (`lambda_table`)."]
    ee = {n: r for n, r in all_res.items() if r["early_exit_points"]}
    L += ["", "accept-submit stops at early exits (the plain agent's run ends there too); it equals section 3's "
          "\"stop on agent submit\" rule, which continues there, on every dataset without early exits (checked by the "
          "script). With early exits: " + ("; ".join(
              f"{n} ({r['early_exit_points']} early-exit points): accept-submit "
              f"{r['baselines']['accept-submit']['success_fixed']:.3f} / ${r['baselines']['accept-submit']['cost_usd']:.4f}, "
              f"continuing at early exits {r['stopper']['stop_on_agent_submit']['success']:.3f} / "
              f"${r['stopper']['stop_on_agent_submit']['cost_usd']:.4f}" for n, r in ee.items()) or "none") + "."]
    L += ["", "## Caveats", "",
          "- Small samples: 24 dev tasks per set, 9 and 5 held-out tasks, ~3 repeats per branch. No intervals here; "
          "see the progress reports for bootstrap intervals.",
          "- Decision points are coarse (steps 10/20 and the agent's submit/exit); a finer stopper could save more, so "
          "the oracle and termination-lag numbers are lower bounds on what stopping could save.",
          "- Always-continue after an agent's own submission is the harness nudging it on; the agent's own behavior is "
          "closer to `stop on agent submit`.",
          "- Oracle and stop-only oracle use held-out results and are upper bounds, not policies."]
    (out / "REPORT.md").write_text("\n".join(L) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--datasets", nargs="*", default=list(DATASETS))
    ap.add_argument("--no-figures", action="store_true")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    all_res, errs = {}, []
    for n in args.datasets:
        all_res[n] = run_dataset(n)
        errs += check_against_reports(n, all_res[n])
        print(f"{n}: done")
    if errs:
        raise SystemExit("numbers do not reproduce results/progress:\n" + "\n".join(errs))
    (args.out / "results.json").write_text(json.dumps(all_res, indent=1, default=str))
    if not args.no_figures:
        for n, r in all_res.items():
            figure(r, args.out / f"fig_{n}.png")
    write_report(all_res, args.out)
    print(f"wrote {args.out}/REPORT.md, results.json" + ("" if args.no_figures else ", figures"))


if __name__ == "__main__":
    main()
