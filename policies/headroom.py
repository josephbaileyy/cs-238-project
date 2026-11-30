"""Honest headroom of recovery decisions (Nov 30). Offline, no model calls. AI-generated (Claude).

    python -m policies.headroom                     # writes results/headroom/{REPORT.md,results.json}

Uses only committed run data, through the same loaders the reports use (policies.evaluate,
policies.pomdp). Three analyses:

1. Headroom. always-continue, the in-sample oracle (policies.pomdp.oracle: per episode the
   best one-recovery-choice plan, chosen AND scored on the same held-out outcomes), and a
   cross-fit oracle that chooses the plan on some repeats and scores it on the held-out
   repeat. Each (decision point, action) has 3 branch repeats (stop has 1: grading the
   current files, which needs no rollout). Fold k (k = 0, 1, 2) chooses with repeats != k
   and scores repeat k; the folds are averaged. A plan with a single outcome (stop) is used
   for both, as it has no sampling noise from the worker. Ties are broken as in the
   in-sample oracle (cheaper plan first); a variant breaks ties toward always-continue.
   Paired bootstrap 95% intervals resample tasks (policies.pomdp.paired_bootstrap).

2. Decomposition of the oracle gain over always-continue (C):
      T  = per task, the best rule among {always-continue} and {action a at the first
           decision point, for every a != continue} (the FixedAction baselines), chosen
           cross-fit as above. Needs only the task identity.
      Ocf = per episode, the best plan (decision point, action), chosen cross-fit.
      Ois = the in-sample oracle.
   Ois - C = (T - C) [task-level] + (Ocf - T) [decision-point-level: when to act, given the
   run] + (Ois - Ocf) [in-sample optimism: choosing and scoring on the same repeats].

3. Failure categories (SWE-bench Pro, 4k vs 32k output cap): the always-continue outcomes
   (continue branches at the last decision point) are labelled by why they failed, read
   from outcomes.jsonl (exit_status, held-out counts) and the trajectories (tool outputs
   "Command timed out after"), and each episode's oracle gain is attributed to its label.

4. All-fail share (Xu et al., arXiv 2609.34215): the share of decision points where every
   action fails on every repeat, and the share of tasks where that holds at every point.
"""

from __future__ import annotations

import argparse
import glob
import itertools
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from .baselines import ACTIONS, AlwaysContinue, FixedAction, Policy
from .evaluate import Episode, _rows, evaluate, rollout
from .pomdp import load_episodes, oracle, paired_bootstrap

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "results" / "headroom"
# The progress reports and the run sets behind them. The glob is read back from each
# report's results.json ("test" if it was played on another set, else "runs").
# nov25-dev merged the restart_full supplements (policies.report_nov25.SUPPLEMENTS).
DATASETS = {
    "nov25-dev": {"report": "results/progress/nov25-dev", "supplements": "runs/stage2-restart-full"},
    "nov25-heldout": {"report": "results/progress/nov25-heldout", "supplements": None},
    "swepro-hard": {"report": "results/progress/swepro-hard", "supplements": None},
    "swepro-hard2": {"report": "results/progress/swepro-hard2", "supplements": None},
    "swepro-heldout": {"report": "results/progress/swepro-heldout", "supplements": None},
}
FAILURE_SETS = ("swepro-hard", "swepro-hard2")     # same 24 tasks, 4,096 vs 32,768 output tokens
N_BOOT, SEED = 2000, 238
CATEGORIES = ("truncation", "timeout", "nothing_collected", "test_failure")
ENV = {"truncation", "timeout"}
TIMEOUT_MARK = "Command timed out after"           # harness/docker_env.py, harness/sandbox.py


# --- plans -----------------------------------------------------------------------------

@dataclass
class Plan:
    """One terminal choice on an episode: continue (on the base path) to decision point i,
    then take `action` there. Its outcomes are that action's branch repeats."""
    i: int
    label: str
    action: str
    first: bool
    last: bool
    ys: list            # held-out success (0/1) per repeat, in repeat order
    cost: float         # base prefix + mean branch cost, as in policies.evaluate.rollout

    @property
    def name(self) -> str:
        return f"{self.action}@{self.label}"

    @property
    def value(self) -> float:
        return mean(self.ys)


class _At(Policy):
    def __init__(self, label: str, action: str):
        self.label, self.action, self.name = label, action, f"{action}@{label}"

    def act(self, obs):
        return self.action if obs.label == self.label else "continue"


def plans(ep: Episode, actions: tuple) -> list[Plan]:
    """Every plan the in-sample oracle considers, without rollback at the first decision
    point (its outcomes are restart's, reused) so each distinct choice appears once."""
    out = []
    for i, cp in enumerate(ep.checkpoints):
        last = i + 1 == len(ep.checkpoints)
        for a in actions:
            if (a == "continue" and not last) or (cp["label"], a) not in ep.outcomes:
                continue
            if a == "rollback" and i == 0:
                continue
            r = rollout(_At(cp["label"], a), ep)
            ys = [float(o.success_fixed) for o in ep.outcomes[(cp["label"], a)]]
            assert abs(mean(ys) - r["success_fixed"]) < 1e-12
            out.append(Plan(i, cp["label"], a, i == 0, last, ys, r["cost_usd"]))
    return out


def is_continue(p: Plan) -> bool:
    return p.action == "continue" and p.last


def first_rule(p: Plan) -> bool:
    """Plans a task-level rule can name: always-continue, or action a at the first decision
    point (FixedAction semantics; rollback there is restart and was dropped)."""
    return is_continue(p) or (p.first and p.action != "continue")


def last_rule(p: Plan) -> bool:
    """Sensitivity: rules 'action a at the last decision point' (always-continue included)."""
    return p.last


def _pick(cands: list[Plan], score, prefer_continue: bool) -> Plan:
    best = max(score(p) for p in cands)
    tied = [p for p in cands if score(p) >= best - 1e-12]
    if prefer_continue and any(is_continue(p) for p in tied):
        return next(p for p in tied if is_continue(p))
    return min(tied, key=lambda p: p.cost)      # oracle's rule: cheaper first; stable on order


def in_sample(ps: list[Plan], keep=lambda p: True) -> Plan:
    return _pick([p for p in ps if keep(p)], lambda p: p.value, False)


def cross_fit(ps: list[Plan], keep=lambda p: True, prefer_continue: bool = False) -> dict:
    """Choose on the repeats != k, score on repeat k; mean over folds k."""
    cands = [p for p in ps if keep(p)]
    K = max(len(p.ys) for p in cands)
    vals, picks = [], []
    for k in range(K):
        def sel(p, k=k):
            rest = [y for j, y in enumerate(p.ys) if j != k] if len(p.ys) > 1 else p.ys
            return mean(rest)
        p = _pick(cands, sel, prefer_continue)
        y = p.ys[k] if len(p.ys) > 1 else p.ys[0]
        vals.append(y)
        picks.append(p.name)
    return {"value": mean(vals), "picks": picks}


# --- data ----------------------------------------------------------------------------------

def dataset(name: str) -> dict:
    cfg = DATASETS[name]
    res = json.loads((REPO / cfg["report"] / "results.json").read_text())
    pattern = res["test"] or res["runs"]
    dirs = [Path(p) for p in sorted(glob.glob(str(REPO / pattern)))
            if ".partial-" not in p and (Path(p) / "summary.json").exists()]
    sup = REPO / cfg["supplements"] if cfg["supplements"] else None
    eps, actions = load_episodes(dirs, sup)
    if list(actions) != res["actions"]:
        raise ValueError(f"{name}: actions {actions} differ from the report's {res['actions']}")
    return {"name": name, "glob": pattern, "episodes": eps, "actions": actions, "report": res}


def per_task(values: dict) -> dict:
    """episode values (run dir -> (task, value)) -> per-task means (the evaluator's averaging)."""
    by = defaultdict(list)
    for task, v in values.values():
        by[task].append(v)
    return {t: mean(v) for t, v in by.items()}


def _pt(d: dict) -> dict:
    return {t: {"success_fixed": v, "cost_usd": 0.0} for t, v in d.items()}


def diff_ci(a: dict, b: dict) -> list:
    """Paired 95% bootstrap interval of mean(a) - mean(b) over tasks (success only)."""
    return paired_bootstrap(_pt(a), _pt(b), 0.0, n=N_BOOT, seed=SEED)


def headroom(ds: dict) -> dict:
    eps, actions = ds["episodes"], ds["actions"]
    rep = ds["report"]["sweep"]["0.0"]
    base = evaluate([AlwaysContinue()] + [FixedAction(a) for a in ACTIONS if a != "continue"]
                    + [FixedAction(a) for a in actions if a not in ACTIONS], eps)
    orc = oracle(eps, 0.0, actions)
    C = {t: v["success_fixed"] for t, v in base["always-continue"]["per_task"].items()}
    reproduced = {"always_continue": base["always-continue"]["summary"]["success_fixed"],
                  "oracle": orc["summary"]["success_fixed"],
                  "report_always_continue": rep["baselines"]["always-continue"]["success_fixed"],
                  "report_oracle": rep["oracle"]["success_fixed"]}
    reproduced["match"] = (abs(reproduced["always_continue"] - reproduced["report_always_continue"]) < 1e-9
                           and abs(reproduced["oracle"] - reproduced["report_oracle"]) < 1e-9)

    ois, ocf, ocf_c, tcf, tis, tlast, choice, folds, rule_folds = {}, {}, {}, {}, {}, {}, {}, {}, {}
    plans_of = {}
    for ep in eps:
        ps = plans(ep, actions)
        plans_of[str(ep.run_dir)] = ps
        key = str(ep.run_dir)
        p = in_sample(ps)
        ois[key] = (ep.task_id, p.value)
        choice[ep.task_id] = p.name
        cf = cross_fit(ps)
        ocf[key] = (ep.task_id, cf["value"])
        folds[ep.task_id] = cf["picks"]
        ocf_c[key] = (ep.task_id, cross_fit(ps, prefer_continue=True)["value"])
        t = cross_fit(ps, first_rule)
        tcf[key] = (ep.task_id, t["value"])
        rule_folds[ep.task_id] = t["picks"]
        tis[key] = (ep.task_id, in_sample(ps, first_rule).value)
        tlast[key] = (ep.task_id, cross_fit(ps, last_rule)["value"])
    pt = {k: per_task(v) for k, v in (("oracle_in_sample", ois), ("oracle_cross_fit", ocf),
                                       ("oracle_cross_fit_ties_continue", ocf_c), ("task_rule_cross_fit", tcf),
                                       ("task_rule_in_sample", tis), ("task_rule_last_cross_fit", tlast))}
    pt["always_continue"] = C
    # the in-sample oracle written here must equal policies.pomdp.oracle
    assert all(abs(pt["oracle_in_sample"][t] - orc["per_task"][t]["success_fixed"]) < 1e-12 for t in C)

    fixed = {n: r for n, r in base.items() if n != "always-continue"}
    best_fixed = max(fixed, key=lambda n: fixed[n]["summary"]["success_fixed"])
    # "action a at the last decision point", for a != continue
    last_fixed = {}
    for a in actions:
        if a == "continue":
            continue
        vals = {}
        for ep in eps:
            p = next((q for q in plans_of[str(ep.run_dir)] if q.last and q.action == a), None)
            if p is None and a == "rollback" and len(ep.checkpoints) == 1:   # rollback at the only point = restart
                p = next(q for q in plans_of[str(ep.run_dir)] if q.last and q.action == "restart")
            vals[str(ep.run_dir)] = (ep.task_id, p.value)
        last_fixed[f"{a}@last"] = per_task(vals)
    best_last = max(last_fixed, key=lambda n: mean(last_fixed[n].values()))

    m = {k: mean(v.values()) for k, v in pt.items()}
    out = {"glob": ds["glob"], "tasks": len(C), "episodes": len(eps), "actions": list(actions),
           "decision_points": sum(len(e.checkpoints) for e in eps), "reproduced": reproduced, "means": m,
           "fixed_first": {n: r["summary"]["success_fixed"] for n, r in fixed.items()},
           "best_fixed_first": {"name": best_fixed, "value": fixed[best_fixed]["summary"]["success_fixed"],
                                "diff_ci": diff_ci({t: v["success_fixed"] for t, v in fixed[best_fixed]["per_task"].items()}, C)},
           "fixed_last": {n: mean(v.values()) for n, v in last_fixed.items()},
           "best_fixed_last": {"name": best_last, "value": mean(last_fixed[best_last].values()),
                               "diff_ci": diff_ci(last_fixed[best_last], C)},
           "ci_vs_continue": {k: diff_ci(v, C) for k, v in pt.items() if k != "always_continue"},
           "decomposition": {
               "task_level": {"value": m["task_rule_cross_fit"] - m["always_continue"],
                              "ci": diff_ci(pt["task_rule_cross_fit"], C)},
               "decision_point_level": {"value": m["oracle_cross_fit"] - m["task_rule_cross_fit"],
                                        "ci": diff_ci(pt["oracle_cross_fit"], pt["task_rule_cross_fit"])},
               "selection": {"value": m["oracle_in_sample"] - m["oracle_cross_fit"],
                             "ci": diff_ci(pt["oracle_in_sample"], pt["oracle_cross_fit"])}},
           "oracle_choice": choice, "oracle_choice_counts": dict(Counter(_kind(c) for c in choice.values())),
           "cross_fit_fold_picks": folds, "task_rule_fold_picks": rule_folds,
           "tasks_with_gain": {"in_sample": sum(pt["oracle_in_sample"][t] > C[t] + 1e-12 for t in C),
                               "cross_fit_pos": sum(pt["oracle_cross_fit"][t] > C[t] + 1e-12 for t in C),
                               "cross_fit_neg": sum(pt["oracle_cross_fit"][t] < C[t] - 1e-12 for t in C)},
           "all_fail": all_fail(eps),
           "per_task": pt}
    # an all-fail task scores 0 under every plan, the in-sample oracle included
    assert all(pt["oracle_in_sample"][t] == 0 for t in out["all_fail"]["all_fail_tasks"])
    return out


def all_fail(eps: list[Episode]) -> dict:
    """All-fail share (Xu et al., arXiv 2609.34215, recommend reporting it next to rankings).

    A decision point is all-fail when every recorded outcome there fails the held-out tests:
    every action (stop, continue, reset_context, rollback, restart, restart_full where
    recorded) on every repeat. Continue at a non-last point includes its repeat 0, the base
    segment. A task is all-fail when every decision point of every one of its episodes is.
    On an all-fail point no recovery choice can help, so policy rankings there say nothing.
    """
    pts = fail_pts = 0
    task_all = defaultdict(lambda: True)
    for ep in eps:
        for cp in ep.checkpoints:
            outs = [o for (lab, _), reps in ep.outcomes.items() if lab == cp["label"] for o in reps]
            if not outs:
                raise ValueError(f"{ep.run_dir}: no outcomes at {cp['label']}")
            dead = not any(o.success_fixed for o in outs)
            pts += 1
            fail_pts += dead
            task_all[ep.task_id] &= dead
    tasks = len(task_all)
    dead_tasks = sorted(t for t, v in task_all.items() if v)
    return {"decision_points": pts, "decision_points_all_fail": fail_pts,
            "share_decision_points": fail_pts / pts if pts else None,
            "tasks": tasks, "tasks_all_fail": len(dead_tasks),
            "share_tasks": len(dead_tasks) / tasks if tasks else None, "all_fail_tasks": dead_tasks}


def _kind(plan_name: str) -> str:
    """'reset_context@cp10' -> 'reset_context@cp10'; early points -> '@early-submit' / '@early-exit'."""
    a, lab = plan_name.split("@", 1)
    return f"{a}@{lab.split('@')[0]}"


# --- failure categories (SWE-bench Pro) -------------------------------------------------------

def _messages(path: Path) -> list:
    return json.loads(path.read_text())["messages"] if path.exists() else []


def _timeouts(msgs: list, skip_ids: set = frozenset()) -> int:
    return sum(1 for m in msgs if m.get("role") == "tool" and m.get("tool_call_id") not in skip_ids
               and TIMEOUT_MARK in (m.get("content") or ""))


def failure_labels(ep: Episode) -> dict:
    """Label each always-continue outcome (continue at the last decision point) that fails.

    Flags, all read from the run data:
      truncation         the continue branch ended in RepeatedFormatError, or the base run
                         ended in it (the last decision point is that early exit)
      timeout            an agent command on the always-continue path timed out (base
                         trajectory, or the branch's own commands; TIMEOUT_MARK in a tool output)
      nothing_collected  held-out grading reported no test at all: passed = failed = error = 0
                         (the definition in results/swepro/NOTES.md, which counts 44 such
                         failing outcomes in swepro-hard)
      test_failure       held-out grading reported results (passed, failed or errored tests)
                         and not all passed
    The primary label is the first flag in that order (truncation > timeout > nothing
    collected > test failure). truncation and timeout are counted as environment-caused.
    """
    rows = _rows(ep.run_dir)
    last = ep.checkpoints[-1]
    base_msgs = _messages(ep.run_dir / "trajectories" / "base.json")
    base_ids = {m.get("tool_call_id") for m in base_msgs if m.get("role") == "tool"}
    base_to = _timeouts(base_msgs)
    base_trunc = last.get("base_exit_status") == "RepeatedFormatError"
    out = []
    for r in sorted((r for r in rows if r["decision_point"] == last["label"] and r["action"] == "continue"),
                    key=lambda r: r["repeat"]):
        h = r["heldout"]
        own = _messages(ep.run_dir / "trajectories" / f"{last['label']}-continue-r{r['repeat']}.json")
        br_to = _timeouts(own, base_ids)
        c = h.get("counts") or {}
        reported = c.get("passed", 0) + c.get("failed", 0) + c.get("error", 0)
        flags = {"truncation": r.get("exit_status") == "RepeatedFormatError" or base_trunc,
                 "timeout": base_to + br_to > 0,
                 "nothing_collected": reported == 0,
                 "test_failure": reported > 0}
        ok = bool(h["all_passed_fixed"])
        out.append({"repeat": r["repeat"], "success": ok, "exit_status": r.get("exit_status"),
                    "base_exit_status": last.get("base_exit_status"), "base_timeouts": base_to,
                    "branch_timeouts": br_to, "heldout_counts": c, "flags": flags,
                    "primary": None if ok else next(k for k in CATEGORIES if flags[k])})
    return {"decision_point": last["label"], "outcomes": out}


def episode_category(labels: dict, env=ENV) -> str | None:
    """The most common primary label among the failing always-continue repeats; ties go to
    the higher-priority label. None when always-continue never fails."""
    prim = [o["primary"] for o in labels["outcomes"] if not o["success"]]
    if not prim:
        return None
    cnt = Counter(prim)
    return max(CATEGORIES, key=lambda k: (cnt[k], -CATEGORIES.index(k)))


def exact_permutation(gains_env: list, gains_agent: list) -> dict:
    """Two-sided exact permutation test of mean(env) - mean(agent) over episodes."""
    allg = gains_env + gains_agent
    n, k = len(allg), len(gains_env)
    if not gains_env or not gains_agent:
        return {"diff": None, "p": None, "n_env": k, "n_agent": n - k}
    obs = mean(gains_env) - mean(gains_agent)
    hits = tot = 0
    for idx in itertools.combinations(range(n), k):
        s = set(idx)
        e = [allg[i] for i in idx]
        a = [allg[i] for i in range(n) if i not in s]
        tot += 1
        hits += abs(mean(e) - mean(a)) >= abs(obs) - 1e-12
    return {"diff": obs, "p": hits / tot, "n_env": k, "n_agent": n - k, "permutations": tot}


def failures(ds: dict, hr: dict) -> dict:
    C, Ois, Ocf = (hr["per_task"][k] for k in ("always_continue", "oracle_in_sample", "oracle_cross_fit"))
    eps = {}
    for ep in ds["episodes"]:
        lab = failure_labels(ep)
        t = ep.task_id
        eps[t] = {"category": episode_category(lab), "continue": C[t], "oracle_in_sample": Ois[t],
                  "oracle_cross_fit": Ocf[t], "gain_in_sample": Ois[t] - C[t], "gain_cross_fit": Ocf[t] - C[t],
                  "oracle_choice": hr["oracle_choice"][t], "cross_fit_picks": hr["cross_fit_fold_picks"][t],
                  "flags_any": {k: any(o["flags"][k] for o in lab["outcomes"] if not o["success"]) for k in CATEGORIES},
                  "labels": lab}
    n = len(eps)
    table = {}
    for cat in CATEGORIES + (None,):
        sub = {t: e for t, e in eps.items() if e["category"] == cat}
        key = cat or "no_failure"
        table[key] = {"episodes": len(sub),
                      "failing_repeats": sum(not o["success"] for e in sub.values() for o in e["labels"]["outcomes"]),
                      "episodes_with_gain": sum(e["gain_in_sample"] > 1e-12 for e in sub.values()),
                      "gain_in_sample_sum": sum(e["gain_in_sample"] for e in sub.values()),
                      "gain_cross_fit_sum": sum(e["gain_cross_fit"] for e in sub.values()),
                      "headroom_in_sample": sum(e["gain_in_sample"] for e in sub.values()) / n,
                      "headroom_cross_fit": sum(e["gain_cross_fit"] for e in sub.values()) / n,
                      "oracle_choices": dict(Counter(_kind(e["oracle_choice"]) for e in sub.values()
                                                     if e["gain_in_sample"] > 1e-12)),
                      "tasks": sorted(sub)}
    tests = {}
    for name, env in (("trunc+timeout", ENV), ("trunc_only", {"truncation"})):
        failing = {t: e for t, e in eps.items() if e["category"] is not None}
        g_env = [failing[t]["gain_in_sample"] for t in sorted(failing) if failing[t]["category"] in env]
        g_ag = [failing[t]["gain_in_sample"] for t in sorted(failing) if failing[t]["category"] not in env]
        c_env = [failing[t]["gain_cross_fit"] for t in sorted(failing) if failing[t]["category"] in env]
        c_ag = [failing[t]["gain_cross_fit"] for t in sorted(failing) if failing[t]["category"] not in env]
        tests[name] = {"env_categories": sorted(env),
                       "in_sample": {**exact_permutation(g_env, g_ag),
                                     "share_of_gain_env": (sum(g_env) / (sum(g_env) + sum(g_ag))
                                                           if sum(g_env) + sum(g_ag) > 0 else None)},
                       "cross_fit": {**exact_permutation(c_env, c_ag), "sum_env": sum(c_env), "sum_agent": sum(c_ag)}}
    rows = sum(len(e["labels"]["outcomes"]) for e in eps.values())
    return {"tasks": n, "continue_outcomes": rows,
            "continue_failures": sum(not o["success"] for e in eps.values() for o in e["labels"]["outcomes"]),
            "max_output_tokens": _max_tokens(ds), "table": table, "hypothesis": tests, "episodes": eps}


def cross_batch(F: dict) -> dict:
    """The same tasks in the 4k batch and the 32k batch, for tasks where always-continue
    fails in either; grouped by the 4k label."""
    a, b = (F[n]["episodes"] for n in FAILURE_SETS)
    rows = {}
    for t in sorted(set(a) & set(b)):
        if a[t]["category"] is None and b[t]["category"] is None:
            continue
        rows[t] = {f"{n}_{k}": F[n]["episodes"][t][k] for n in FAILURE_SETS
                   for k in ("category", "continue", "gain_in_sample", "gain_cross_fit")}
    groups = {}
    for name, sel in (("environment (4k label truncation/timeout)", lambda c: c in ENV),
                      ("agent (4k label nothing_collected/test_failure)", lambda c: c is not None and c not in ENV)):
        ts = [t for t in rows if sel(a[t]["category"])]
        groups[name] = {"tasks": len(ts),
                        "continue_4k": mean(a[t]["continue"] for t in ts) if ts else None,
                        "continue_32k": mean(b[t]["continue"] for t in ts) if ts else None,
                        "gain_in_sample_4k": sum(a[t]["gain_in_sample"] for t in ts),
                        "gain_in_sample_32k": sum(b[t]["gain_in_sample"] for t in ts)}
    return {"rows": rows, "groups": groups}


def validation(ds: dict) -> dict:
    """Run-wide counts of the same signals, for comparison with results/swepro/NOTES.md."""
    v = Counter()
    for ep in ds["episodes"]:
        for r in _rows(ep.run_dir):
            if r.get("reused_from", "").startswith("restart repeat"):
                continue
            if r["action"] != "stop":
                v["rollout_rows"] += 1
                v["RepeatedFormatError_rows"] += r.get("exit_status") == "RepeatedFormatError"
            h, c = r["heldout"], r["heldout"].get("counts") or {}
            if not h["all_passed_fixed"]:
                v["failing_outcomes"] += 1
                v["nothing_collected_failing"] += c.get("passed", 0) + c.get("failed", 0) + c.get("error", 0) == 0
        seen, seen_to = set(), set()
        for f in sorted((ep.run_dir / "trajectories").glob("*.json")):
            for m in _messages(f):
                if m.get("role") != "tool":
                    continue
                ts = (m.get("extra") or {}).get("timestamp")
                to = TIMEOUT_MARK in (m.get("content") or "")
                v["commands_raw"] += 1
                v["timeouts_raw"] += to
                seen.add(ts)
                if to:
                    seen_to.add(ts)
        v["commands_unique"] += len(seen)
        v["timeouts_unique"] += len(seen_to)
    keys = ("rollout_rows", "RepeatedFormatError_rows", "failing_outcomes", "nothing_collected_failing",
            "commands_raw", "timeouts_raw", "commands_unique", "timeouts_unique")
    return {k: v[k] for k in keys}


def _max_tokens(ds: dict) -> list:
    return sorted({json.loads((e.run_dir / "manifest.json").read_text())["config"]["worker"]["max_output_tokens"]
                   for e in ds["episodes"]})


# --- report ------------------------------------------------------------------------------------

def f3(x) -> str:
    return "-" if x is None else f"{x:.3f}"


def ci(c) -> str:
    return f"[{c[0]:+.3f}, {c[1]:+.3f}]"


def write(res: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=1, default=str))
    H = res["headroom"]
    L = ["# Honest headroom of recovery decisions", "",
         "AI-generated (Claude). Generated by `python -m policies.headroom` from committed run data; every number "
         "below is printed by that script (`results.json` holds the same numbers and the per-task values). "
         "No model calls. Success means the held-out tests pass (fixed checker); lambda = 0 throughout.", "",
         "## 1. Reproduction of the existing reports", "",
         "always-continue (policies.evaluate) and the in-sample oracle (policies.pomdp.oracle) recomputed from the run "
         "data, against `results/progress/<dataset>/results.json` (sweep lambda = 0).", "",
         "| Dataset | Runs | Tasks | always-continue (here / report) | oracle (here / report) | Match |",
         "|---|---|---:|---:|---:|---|"]
    for n, h in H.items():
        r = h["reproduced"]
        L.append(f"| {n} | `{h['glob']}` | {h['tasks']} | {f3(r['always_continue'])} / {f3(r['report_always_continue'])} | "
                 f"{f3(r['oracle'])} / {f3(r['report_oracle'])} | {'yes' if r['match'] else '**NO**'} |")
    L += ["", "## 2. Headroom: in-sample vs. cross-fit oracle", "",
          "- **In-sample oracle**: per episode, the best plan (continue along the base run to a decision point, then one "
          "action there), chosen and scored on the same branch repeats (as in the reports).",
          "- **Cross-fit oracle**: the same choice made on 2 of the 3 repeats and scored on the third, rotated over the "
          "3 folds and averaged. `stop` has one outcome (grading the current files, no rollout) and is used in every fold. "
          "Ties go to the cheaper plan, as in the in-sample oracle; the last column breaks ties toward always-continue instead.",
          "- **Best fixed action**: the best single action other than continue, applied by every task at the first "
          "decision point (the FixedAction baselines), or at the last one. Picked as the best of 5 on the same data, "
          "so slightly optimistic.",
          "- Intervals: paired bootstrap over tasks (2,000 resamples, seed 238), difference to always-continue.", "",
          "| Dataset | Tasks | always-continue | in-sample oracle | diff [95%] | cross-fit oracle | diff [95%] | "
          "cross-fit, ties to continue |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for n, h in H.items():
        m, c = h["means"], h["ci_vs_continue"]
        L.append(f"| {n} | {h['tasks']} | {f3(m['always_continue'])} | {f3(m['oracle_in_sample'])} | "
                 f"{m['oracle_in_sample'] - m['always_continue']:+.3f} {ci(c['oracle_in_sample'])} | "
                 f"{f3(m['oracle_cross_fit'])} | {m['oracle_cross_fit'] - m['always_continue']:+.3f} "
                 f"{ci(c['oracle_cross_fit'])} | {f3(m['oracle_cross_fit_ties_continue'])} |")
    L += ["", "| Dataset | best fixed action at the first point | diff vs. continue [95%] | "
          "best fixed action at the last point | diff vs. continue [95%] |", "|---|---|---:|---|---:|"]
    for n, h in H.items():
        b, bl, m = h["best_fixed_first"], h["best_fixed_last"], h["means"]
        L.append(f"| {n} | {b['name']} {f3(b['value'])} | {b['value'] - m['always_continue']:+.3f} {ci(b['diff_ci'])} | "
                 f"{bl['name']} {f3(bl['value'])} | {bl['value'] - m['always_continue']:+.3f} {ci(bl['diff_ci'])} |")
    L += ["", "Tasks where the oracle beats always-continue (in-sample), and where the cross-fit oracle is above / below it. "
          "The oracle's choice counts include ties: equally successful plans go to the cheapest, so `stop` is listed "
          "wherever stopping already passes, or where nothing passes.", ""]
    for n, h in H.items():
        g = h["tasks_with_gain"]
        L.append(f"- {n}: {g['in_sample']} of {h['tasks']} in-sample; cross-fit {g['cross_fit_pos']} above, "
                 f"{g['cross_fit_neg']} below. In-sample oracle choices: "
                 + ", ".join(f"{k} {v}" for k, v in sorted(h["oracle_choice_counts"].items())) + ".")

    L += ["", "## 3. Task-level vs. decision-point-level headroom", "",
          "Definitions (per task, then averaged over tasks; each task has one episode in every dataset here):", "",
          "- C = always-continue.",
          "- T = **task-level rule, cross-fit**: per task, choose one rule from {always-continue} and {take action a at "
          "the first decision point, for each a != continue}, using 2 repeats, and score it on the third (3 folds). "
          "A controller that only knows which task it is on, and never looks at the run, can follow such a rule.",
          "- Ocf = cross-fit oracle (section 2): any plan, i.e. also *when* to act (first or last decision point) "
          "given the run that happened.",
          "- Ois = in-sample oracle.", "",
          "Ois - C = (T - C) task-level + (Ocf - T) decision-point-level + (Ois - Ocf) in-sample optimism (choosing and scoring on the same repeats).", "",
          "Note: every episode has at most 2 decision points, so per-task rules that may also name the last decision "
          "point would cover every plan and T would equal Ocf. The split is identified only by fixing *when* a "
          "task-level rule acts (here: at the first point, as the FixedAction baselines do). T-last (rules 'action a at "
          "the last point', cross-fit) is shown for comparison. The split is in the spirit of Srinivasan et al. (arXiv 2610.35971, Sec. III-F, Eqs. 5-6) "
          "but is not their decomposition: theirs is a covariance split of a learned restart policy's gain over matched random "
          "restarting, ours is a telescoping sum over policy classes against always-continue. Their 'within-task selection' "
          "is unrelated to our in-sample optimism term.", "",
          "| Dataset | C | T (cross-fit) | T-last (cross-fit) | Ocf | Ois | task-level T-C [95%] | "
          "decision-point Ocf-T [95%] | in-sample optimism Ois-Ocf [95%] |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for n, h in H.items():
        m, d = h["means"], h["decomposition"]
        L.append(f"| {n} | {f3(m['always_continue'])} | {f3(m['task_rule_cross_fit'])} | {f3(m['task_rule_last_cross_fit'])} | "
                 f"{f3(m['oracle_cross_fit'])} | {f3(m['oracle_in_sample'])} | "
                 + " | ".join(f"{d[k]['value']:+.3f} {ci(d[k]['ci'])}" for k in ("task_level", "decision_point_level", "selection"))
                 + " |")

    F = res["failures"]
    L += ["", "## 4. Where the headroom comes from: SWE-bench Pro, 4k vs. 32k output tokens", "",
          "Unit: the episode (one per task). Each always-continue outcome (the 3 continue branches at the last decision "
          "point) that fails held-out is labelled from the run data:", "",
          "- **truncation**: the continue branch ended in `RepeatedFormatError` (3 replies in a row cut off at the output "
          "limit; `exit_status` in outcomes.jsonl), or the base run ended that way (the last decision point is that early exit; "
          "`base_exit_status` in the checkpoint).",
          f"- **timeout**: some agent command on the always-continue path (base trajectory, or the branch's own commands) "
          f"printed `{TIMEOUT_MARK}` (trajectories/*.json).",
          "- **nothing collected**: held-out grading reported no test at all (passed = failed = error = 0), the "
          "definition in `results/swepro/NOTES.md`.",
          "- **test failure**: held-out grading reported test results (passed, failed or errored) and not all passed.", "",
          "The same rules over every graded outcome and trajectory file of each batch (rollback rows that reuse restart "
          "counted once), to compare with the counts in `results/swepro/NOTES.md`. 'raw' counts every tool output in "
          "every trajectory file; branch files repeat their checkpoint's history, so 'unique' counts each executed "
          "command once (by its execution timestamp).", ""]
    for n, v in res["validation"].items():
        L.append(f"- {n}: " + "; ".join(f"{k.replace('_', ' ')} {x}" for k, x in v.items()) + ".")
    L += ["",
          "Primary label: the first of these that applies. An episode gets the most common primary label among its failing "
          "continue repeats (ties: the earlier label). Its oracle gain (oracle - always-continue on that task) is attributed "
          "to that label. Environment-caused = truncation or timeout. 'Headroom' columns are the label's share of the "
          "dataset-level gain (sum of gains / number of tasks), so they add up to the oracle - continue difference.", ""]
    for n, f in F.items():
        L += [f"### {n} (max output tokens {', '.join(map(str, f['max_output_tokens']))})", "",
              f"{f['tasks']} tasks; {f['continue_failures']} of {f['continue_outcomes']} always-continue outcomes fail.", "",
              "| Label | Episodes | Failing continue outcomes | Episodes with oracle gain | Headroom in-sample | "
              "Headroom cross-fit | Oracle's choice where it gains |", "|---|---:|---:|---:|---:|---:|---|"]
        for k, r in f["table"].items():
            L.append(f"| {k} | {r['episodes']} | {r['failing_repeats']} | {r['episodes_with_gain']} | "
                     f"{r['headroom_in_sample']:+.3f} | {r['headroom_cross_fit']:+.3f} | "
                     + (", ".join(f"{a} {c}" for a, c in sorted(r["oracle_choices"].items())) or "-") + " |")
        L += ["", "Episodes where always-continue fails at least once:", "",
              "| Task | Label | Flags on failing outcomes | Timed-out commands (base / failing branches) | continue | "
              "oracle in-sample | oracle cross-fit | oracle choice | cross-fit picks (3 folds) |",
              "|---|---|---|---:|---:|---:|---:|---|---|"]
        for t, e in sorted(f["episodes"].items()):
            if e["category"] is None:
                continue
            flags = ", ".join(k for k in CATEGORIES if e["flags_any"][k])
            outs = e["labels"]["outcomes"]
            tos = f"{outs[0]['base_timeouts']} / {sum(o['branch_timeouts'] for o in outs if not o['success'])}"
            L.append(f"| {t} | {e['category']} | {flags} | {tos} | {f3(e['continue'])} | {f3(e['oracle_in_sample'])} | "
                     f"{f3(e['oracle_cross_fit'])} | {e['oracle_choice']} | {', '.join(e['cross_fit_picks'])} |")
        L += ["", "Hypothesis: recovery gains more where failures are environment-caused. Exact two-sided permutation "
              "test over the failing episodes of mean gain (environment) - mean gain (agent):", "",
              "| Environment labels | n env / n agent | in-sample diff | p | env share of in-sample gain | "
              "cross-fit diff | p | cross-fit gain sum env / agent |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for name, tst in f["hypothesis"].items():
            a, b = tst["in_sample"], tst["cross_fit"]
            L.append(f"| {' + '.join(tst['env_categories'])} | {a['n_env']} / {a['n_agent']} | {f3(a['diff'])} | "
                     f"{f3(a['p'])} | {f3(a['share_of_gain_env'])} | {f3(b['diff'])} | {f3(b['p'])} | "
                     f"{b['sum_env']:+.3f} / {b['sum_agent']:+.3f} |")
        L.append("")
    X = res.get("cross_batch")
    if X:
        a, b = FAILURE_SETS
        L += ["### The same tasks in both batches", "",
              f"Tasks where always-continue fails at least once in either batch ({a}: 4k output, 2 CPUs; {b}: 32k output, "
              "6 CPUs). Gains are oracle - always-continue on the task (in-sample / cross-fit).", "",
              f"| Task | {a} label | continue | gain | {b} label | continue | gain |", "|---|---|---:|---:|---|---:|---:|"]
        for t, r in X["rows"].items():
            L.append(f"| {t} | {r[a + '_category'] or 'no failure'} | {f3(r[a + '_continue'])} | "
                     f"{r[a + '_gain_in_sample']:+.3f} / {r[a + '_gain_cross_fit']:+.3f} | {r[b + '_category'] or 'no failure'} | "
                     f"{f3(r[b + '_continue'])} | {r[b + '_gain_in_sample']:+.3f} / {r[b + '_gain_cross_fit']:+.3f} |")
        L += ["", f"| Group (by {a} label) | Tasks | continue, {a} | continue, {b} | in-sample gain sum, {a} | "
              f"in-sample gain sum, {b} |", "|---|---:|---:|---:|---:|---:|"]
        for g, r in X["groups"].items():
            L.append(f"| {g} | {r['tasks']} | {f3(r['continue_4k'])} | {f3(r['continue_32k'])} | "
                     f"{r['gain_in_sample_4k']:+.3f} | {r['gain_in_sample_32k']:+.3f} |")
        L.append("")
    L += ["## 5. All-fail share", "",
          "Xu et al. (arXiv 2609.34215) recommend reporting how often every action fails, since rankings over such "
          "points look stable while success is zero. A decision point is **all-fail** when every recorded outcome "
          "there fails the held-out tests: every action (stop, continue, reset_context, rollback, restart, "
          "restart_full) on every repeat, continue's base-segment repeat included. A task is all-fail when every one "
          "of its decision points is. No recovery choice can help on an all-fail point.", "",
          "| Dataset | Decision points | all-fail | share | Tasks | all-fail at every point | share | All-fail tasks |",
          "|---|---:|---:|---:|---:|---:|---:|---|"]
    for n, h in H.items():
        a = h["all_fail"]
        L.append(f"| {n} | {a['decision_points']} | {a['decision_points_all_fail']} | {f3(a['share_decision_points'])} | "
                 f"{a['tasks']} | {a['tasks_all_fail']} | {f3(a['share_tasks'])} | "
                 f"{', '.join(a['all_fail_tasks']) or '-'} |")
    L.append("")
    L += ["## Caveats printed by the script", ""] + [f"- {c}" for c in res["caveats"]]
    (out / "REPORT.md").write_text("\n".join(L) + "\n")


def caveats(res: dict) -> list:
    out = []
    for n, h in res["headroom"].items():
        if not h["reproduced"]["match"]:
            out.append(f"{n}: reproduced numbers differ from the report.")
    for n, f in res["failures"].items():
        tab = f["table"]
        nfail = sum(r["episodes"] for k, r in tab.items() if k != "no_failure")
        out.append(f"{n}: {nfail} of {f['tasks']} episodes have any always-continue failure; every label row rests on "
                   f"at most {max(r['episodes'] for k, r in tab.items() if k != 'no_failure')} episodes.")
        for t, e in sorted(f["episodes"].items()):
            if e["category"] == "timeout":
                o = e["labels"]["outcomes"]
                out.append(f"{n}: {t} is labelled timeout on {o[0]['base_timeouts']} timed-out command(s) in its base run "
                           f"and {sum(x['branch_timeouts'] for x in o if not x['success'])} in its failing continue branches; "
                           "its held-out tests ran, so the label says a timeout happened on the path, not that it caused the failure.")
    out.append("The environment/agent split changes with the definition: compare the two rows of each hypothesis table.")
    out.append("Cross-fit uses one held-out repeat per fold, so each cross-fit value is a mean of 3 single outcomes; "
               "it removes selection optimism but is itself noisy.")
    out.append("All datasets have one episode (base trajectory) per task, so resampling tasks also resamples episodes.")
    return out


def run(names=tuple(DATASETS)) -> dict:
    data = {n: dataset(n) for n in names}
    res = {"datasets": list(names), "headroom": {n: headroom(d) for n, d in data.items()}}
    res["failures"] = {n: failures(data[n], res["headroom"][n]) for n in FAILURE_SETS if n in data}
    res["validation"] = {n: validation(data[n]) for n in FAILURE_SETS if n in data}
    res["cross_batch"] = cross_batch(res["failures"]) if all(n in data for n in FAILURE_SETS) else {}
    res["caveats"] = caveats(res)
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    res = run()
    write(res, args.out)
    for n, h in res["headroom"].items():
        m = h["means"]
        print(f"{n:15} C {m['always_continue']:.3f}  Ois {m['oracle_in_sample']:.3f}  Ocf {m['oracle_cross_fit']:.3f}  "
              f"T {m['task_rule_cross_fit']:.3f}  match={h['reproduced']['match']}")
    print(f"wrote {args.out}/REPORT.md")


if __name__ == "__main__":
    main()
