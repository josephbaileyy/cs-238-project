"""Value of information vs. value of action (Nov 30). Offline, no model calls. AI-generated (Claude).

    python -m policies.voi                  # writes results/voi/{REPORT.md,results.json}

Every number in REPORT.md is printed by this script from results.json, which it writes.
Before writing, it recomputes always-continue, the oracle, the best baseline and the fitted
POMDPs and checks them against results/progress/*/results.json, results/cost_frontier/
results.json and results/headroom/results.json; it raises if any differs.

Policies are scored with policies.evaluate.rollout: one terminal choice per episode, its
outcome the mean over that action's repeats, cost = base prefix + mean branch cost, reward =
success - lambda * cost, averaged per task. Fitted policies are leave-one-task-out on the
dev sets and fitted on the dev set for the held-out sets, as in the progress reports.

1. Bound on any policy over these decision points and actions: in-sample and cross-fit
   oracle minus the best baseline, for all actions, recovery-only (continue + reset_context /
   rollback / restart / restart_full) and stop-only (continue + stop).
2. Value of perfect state information: the progress-state POMDP's model acting on the true
   state (done / partial / none / broken), per action set, minus always-continue. Also
   "stop at the first done point" and the best state -> action map (fitted, and in-sample).
3. Value of the observable information: the best observable policy per action set
   (baselines, both POMDPs, the progress POMDP restricted to each action set, and six
   alternative formulations), and the share of (2) it captures.
4. Why: leave-one-task-out AUC of detecting "done" at unsubmitted decision points and
   "continuing will fail" at not-done points, with task-bootstrap intervals; and the
   threshold P(done) above which stopping pays at each lambda.
5. A tally of every policy-vs-baseline interval in this report.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from . import headroom, pomdp, progress
from . import voi_models as vm
from .baselines import baselines
from .evaluate import rollout

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "results" / "voi"
PROGRESS = REPO / "results" / "progress"
DATASETS = ("nov25-dev", "nov25-heldout", "swepro-hard", "swepro-hard2", "swepro-heldout")
LAMBDAS = (0.0, 1.0, 3.0, 10.0, 30.0, 100.0)
SETS = ("all", "recovery", "stop")
N_BOOT, SEED = 2000, 238
TOL = 1e-9
HEADLINE_LAMBDA = 10.0
SHARE_MIN = 0.005      # share captured is shown only when the perfect-state gain is >= this and its interval is above 0
COMMAND = "~/.cache/cs238/venvs/harness/bin/python -m policies.voi"

# Which actions each baseline can take (policies/baselines.py). always-continue is in every set.
BASELINE_SET = {"always-continue": ("all", "recovery", "stop"),
                "stop-on-submit-and-visible-pass": ("all", "stop"),
                "reference:stop-on-visible-pass-naive": ("all", "stop"),
                "fixed-stop": ("all", "stop"), "accept-submit": ("all", "stop"),
                "restart-after-1-failures": ("all", "recovery"), "restart-after-2-failures": ("all", "recovery"),
                "fixed-reset_context": ("all", "recovery"), "fixed-rollback": ("all", "recovery"),
                "fixed-restart": ("all", "recovery"), "fixed-restart_full": ("all", "recovery"),
                "reset-at-last": ("all", "recovery")}
OBSERVABLE = ("pomdp-exact", "pomdp-qmdp", "progress-exact", "progress-qmdp",
              "progress-exact[recovery]", "progress-exact[stop]") + vm.VARIANTS
PERFECT = ("true-state[all]", "true-state[recovery]", "true-state[stop]", "stop-at-first-done",
           "state-map[all]", "state-map[recovery]", "state-map[stop]")
CAPS = ("state-map-in-sample[all]", "state-map-in-sample[recovery]", "state-map-in-sample[stop]")


# --- data ----------------------------------------------------------------------------------

_CACHE: dict = {}


def _report(name: str) -> dict:
    return json.loads((PROGRESS / name / "results.json").read_text())


def spec(name: str) -> dict:
    """Leave-one-task-out (train None) or the dev set a held-out report was fitted on."""
    rep = _report(name)
    if rep["test"] is None:
        return {"name": name, "train": None, "runs": rep["runs"]}
    train = [n for n in DATASETS if _report(n)["test"] is None and _report(n)["runs"] == rep["runs"]]
    if len(train) != 1:
        raise ValueError(f"{name}: cannot identify the dev set it was fitted on ({train})")
    return {"name": name, "train": train[0], "runs": rep["test"]}


def data(name: str) -> dict:
    if name not in _CACHE:
        ds = headroom.dataset(name)          # same globs and supplements as the reports; actions checked
        eps = ds["episodes"]
        if max(Counter(e.task_id for e in eps).values()) > 1:
            raise ValueError(f"{name}: expected one episode per task")
        eps = sorted(eps, key=lambda e: e.task_id)
        _CACHE[name] = {"name": name, "glob": ds["glob"], "episodes": eps, "actions": ds["actions"],
                        "items": {e.task_id: (vm.decision_points(e), vm.plans(e, ds["actions"])) for e in eps},
                        "ppts": {e.task_id: progress.points(e) for e in eps}}
    return _CACHE[name]


def folds(name: str):
    """(test episodes, training data dict restricted to the training tasks)."""
    sp, d = spec(name), data(name)
    if sp["train"] is None:
        for ep in d["episodes"]:
            t = ep.task_id
            yield [ep], {"episodes": [e for e in d["episodes"] if e.task_id != t], "actions": d["actions"],
                         "items": [v for u, v in d["items"].items() if u != t],
                         "ppts": [p for u, v in d["ppts"].items() if u != t for p in v]}
    else:
        tr = data(sp["train"])
        yield d["episodes"], {"episodes": tr["episodes"], "actions": tr["actions"], "items": list(tr["items"].values()),
                              "ppts": [p for v in tr["ppts"].values() for p in v]}


# --- scoring -------------------------------------------------------------------------------

def play(policy, ep, state_of: dict) -> dict:
    r = rollout(policy, ep)
    return {"s": r["success_fixed"], "c": r["cost_usd"], "a": r["action"], "st": state_of[r["decision_point"]]}


def rewards(per_task: dict, lam: float) -> dict:
    return {t: v[0] - lam * v[1] for t, v in per_task.items()}


def mean_reward(per_task: dict, lam: float) -> float:
    return mean(rewards(per_task, lam).values())


def paired_ci(a: dict, b: dict, n: int = N_BOOT, seed: int = SEED) -> list:
    """95% interval of mean(a - b), tasks resampled (the same draws as policies.pomdp.paired_bootstrap)."""
    if set(a) != set(b):
        raise ValueError("paired_ci needs the same tasks")
    rng, tasks = random.Random(seed), sorted(a)
    d, m = {t: a[t] - b[t] for t in tasks}, len(tasks)
    v = sorted(math.fsum(d[rng.choice(tasks)] for _ in tasks) / m for _ in range(n))
    return [v[int(0.025 * n)], v[int(0.975 * n) - 1]]


def _entry(results: list, lam_specific: bool = True) -> dict:
    per_task = {r["t"]: [r["s"], r["c"]] for r in results}
    return {"per_task": per_task, "success": mean(v[0] for v in per_task.values()),
            "cost": mean(v[1] for v in per_task.values()),
            "choices": dict(sorted(Counter(f"{r['a']}@{r['st']}" for r in results).items()))}


def evaluate_policies(name: str) -> dict:
    """name -> {"set", "kind", "by_lambda": {L: entry}} for every policy in the report."""
    d = data(name)
    states = {e.task_id: {p.label: p.state for p in d["items"][e.task_id][0]} for e in d["episodes"]}
    out: dict = {}

    def add(pname, aset, kind, L, rows):
        out.setdefault(pname, {"set": aset, "kind": kind, "by_lambda": {}})["by_lambda"][L] = _entry(rows)

    # baselines and stop-at-first-done: no fitting, the same choice at every lambda
    extra = [a for a in d["actions"] if a in pomdp.EXTRA_ACTIONS]
    for pol in baselines(extra_actions=extra):
        if pol.name not in BASELINE_SET:
            raise ValueError(f"baseline {pol.name} has no action set in BASELINE_SET")
        rows = [{"t": e.task_id, **play(pol, e, states[e.task_id])} for e in d["episodes"]]
        for L in map(str, LAMBDAS):
            add(pol.name, BASELINE_SET[pol.name], "baseline", L, rows)
    rows = [{"t": e.task_id, **play(vm.StopAtDone(states[e.task_id]), e, states[e.task_id])} for e in d["episodes"]]
    for L in map(str, LAMBDAS):
        add("stop-at-first-done", ("stop",), "perfect-state", L, rows)

    acc = defaultdict(list)      # (policy, L) -> rows
    for test_eps, tr in folds(name):
        old = pomdp.fit(tr["episodes"], tr["actions"])                     # lambda-free fits, shared
        prog = {s: progress.fit(tr["ppts"], vm.set_actions(tr["actions"], s)) for s in SETS}
        for lam in LAMBDAS:
            L = str(lam)
            variants = {v: vm.make_variant(v, tr["items"], lam, tr["actions"]) for v in vm.VARIANTS}
            maps = {s: vm.fit_map(tr["items"], vm.state_key, lam, s) for s in SETS}
            for ep in test_eps:
                t, st = ep.task_id, states[ep.task_id]
                pts = d["items"][t][0]
                obs_by_label = {p.label: p.obs for p in d["ppts"][t]}
                pols = {f"pomdp-{m}": pomdp.BeliefPolicy(old, lam, m) for m in ("exact", "qmdp")}
                pols |= {f"progress-{m}": progress.ProgressPolicy(prog["all"], lam, m, obs_by_label) for m in ("exact", "qmdp")}
                pols |= {f"progress-exact[{s}]": progress.ProgressPolicy(prog[s], lam, "exact", obs_by_label)
                         for s in ("recovery", "stop")}
                pols |= {v: mk(pts) for v, mk in variants.items()}
                pols |= {f"true-state[{s}]": vm.TrueStatePolicy(prog[s], lam, st) for s in SETS}
                pols |= {f"state-map[{s}]": vm.map_policy(*maps[s], vm.state_key, pts, "state-map") for s in SETS}
                for pn, pol in pols.items():
                    acc[(pn, L)].append({"t": t, **play(pol, ep, st)})
    for (pn, L), rows in acc.items():
        if pn in OBSERVABLE:
            aset = {"progress-exact[recovery]": "recovery", "progress-exact[stop]": "stop"}.get(pn, vm.VARIANT_SET.get(pn, "all"))
            kind = "observable"
        else:
            aset, kind = pn.split("[")[1].rstrip("]"), "perfect-state"
        add(pn, tuple(sorted({"all", aset})), kind, L, rows)

    # in-sample caps: the best state -> action map fitted and played on the same tasks
    items = list(d["items"].values())
    for lam in LAMBDAS:
        for s in SETS:
            m = vm.fit_map(items, vm.state_key, lam, s)
            rows = [{"t": e.task_id, **play(vm.map_policy(*m, vm.state_key, d["items"][e.task_id][0], "cap"), e,
                                            states[e.task_id])} for e in d["episodes"]]
            add(f"state-map-in-sample[{s}]", tuple(sorted({"all", s})), "cap", str(lam), rows)

    # every policy stays inside its declared action set
    for pn, p in out.items():
        for L, e in p["by_lambda"].items():
            used = {k.split("@")[0] for k in e["choices"]}
            narrow = [s for s in p["set"] if s != "all"]
            for s in narrow:
                bad = {a for a in used if not vm.in_set(a, s)}
                if bad:
                    raise AssertionError(f"{name} {pn} lambda={L}: took {bad}, outside its set {s}")
    return out


def oracles(name: str) -> dict:
    """aset -> L -> in-sample and cross-fit oracle per task ([success, cost] / reward)."""
    d = data(name)
    out = {}
    for s in SETS:
        out[s] = {}
        for lam in LAMBDAS:
            ins, cf, picks = {}, {}, {}
            for t, (_, ps) in d["items"].items():
                p = vm.oracle_in_sample(ps, lam, s)
                ins[t] = [mean(p.ys), p.cost]
                c = vm.oracle_cross_fit(ps, lam, s)
                cf[t] = c["value"]
                picks[t] = c["picks"]
            out[s][str(lam)] = {"in_sample": ins, "cross_fit": cf}
            if s == "all":
                out[s][str(lam)]["cross_fit_picks"] = picks
    return out


# --- sections ------------------------------------------------------------------------------

def best_in(pols: dict, aset: str, L: str, kinds=("baseline",)) -> str:
    """Highest mean reward among the policies of these kinds in the action set; ties go to
    the earlier one (policies.baselines order for baselines, as the reports pick them)."""
    lam = float(L)
    cands = [n for n, p in pols.items() if p["kind"] in kinds and aset in p["set"]]
    return max(cands, key=lambda n: mean_reward(pols[n]["by_lambda"][L]["per_task"], lam))


def _diff(a: dict, b: dict) -> dict:
    return {"value": mean(a.values()) - mean(b.values()), "ci": paired_ci(a, b)}


def bound_section(pols: dict, orc: dict) -> dict:
    out = {}
    for s in SETS:
        out[s] = {}
        for lam in LAMBDAS:
            L = str(lam)
            B = best_in(pols, s, L)
            rB = rewards(pols[B]["by_lambda"][L]["per_task"], lam)
            rAC = rewards(pols["always-continue"]["by_lambda"][L]["per_task"], lam)
            ins = rewards(orc[s][L]["in_sample"], lam)
            cf = orc[s][L]["cross_fit"]
            # the bound holds for every tested policy whose actions are in the set, on every task
            worst = max((v - ins[t] for n, p in pols.items() if s in p["set"]
                         for t, v in rewards(p["by_lambda"][L]["per_task"], lam).items()), default=0.0)
            out[s][L] = {"best_baseline": B, "B": mean(rB.values()), "AC": mean(rAC.values()),
                         "in_sample": mean(ins.values()), "cross_fit": mean(cf.values()),
                         "in_sample_minus_B": _diff(ins, rB), "cross_fit_minus_B": _diff(cf, rB),
                         "policies_checked": sum(s in p["set"] for p in pols.values()),
                         "max_policy_minus_in_sample": worst,
                         "cross_fit_minus_in_sample_max": max(cf[t] - ins[t] for t in ins)}
    return out


def voi_section(pols: dict, orc: dict) -> dict:
    out = {}
    for s in SETS:
        out[s] = {}
        for lam in LAMBDAS:
            L = str(lam)
            r = lambda n: rewards(pols[n]["by_lambda"][L]["per_task"], lam)
            AC = r("always-continue")
            row = {"AC": mean(AC.values()), "true_state": _diff(r(f"true-state[{s}]"), AC),
                   "state_map": _diff(r(f"state-map[{s}]"), AC),
                   "state_map_in_sample": _diff(r(f"state-map-in-sample[{s}]"), AC),
                   "oracle_cross_fit": _diff(orc[s][L]["cross_fit"], AC),
                   "oracle_in_sample": _diff(rewards(orc[s][L]["in_sample"], lam), AC),
                   "true_state_choices": pols[f"true-state[{s}]"]["by_lambda"][L]["choices"]}
            if s == "stop":
                row["stop_at_first_done"] = _diff(r("stop-at-first-done"), AC)
            obs = best_in(pols, s, L, kinds=("baseline", "observable"))
            row["best_observable"] = {"name": obs, **_diff(r(obs), AC)}
            B = best_in(pols, s, L)
            row["best_baseline"] = {"name": B, **_diff(r(B), AC)}
            ts = row["true_state"]
            ok = ts["value"] >= SHARE_MIN and ts["ci"][0] > 0
            row["share_captured"] = row["best_observable"]["value"] / ts["value"] if ok else None
            row["share_captured_by_best_baseline"] = row["best_baseline"]["value"] / ts["value"] if ok else None
            out[s][L] = row
    return out


def tally_section(all_res: dict) -> dict:
    """Every interval of a policy minus the best baseline (all actions) in this report."""
    groups = {"observable": OBSERVABLE, "perfect_state_vs_always_continue": PERFECT}
    out = {}
    for g, names in groups.items():
        rows = []
        for ds, res in all_res.items():
            for lam in LAMBDAS:
                L = str(lam)
                pols = res["policies"]
                ref = "always-continue" if g != "observable" else res["bound"]["all"][L]["best_baseline"]
                rref = rewards(pols[ref]["by_lambda"][L]["per_task"], lam)
                for n in names:
                    rp = rewards(pols[n]["by_lambda"][L]["per_task"], lam)
                    ci = paired_ci(rp, rref)
                    same = all(abs(rp[t] - rref[t]) < 1e-12 for t in rp)
                    rows.append({"dataset": ds, "lambda": lam, "policy": n, "reference": ref,
                                 "diff": mean(rp.values()) - mean(rref.values()), "ci": ci, "identical": same})
        above = [r for r in rows if r["ci"][0] > 0]
        below = [r for r in rows if r["ci"][1] < 0]
        out[g] = {"intervals": len(rows), "above": len(above), "below": len(below),
                  "identical_on_every_task": sum(r["identical"] for r in rows),
                  "not_identical": sum(not r["identical"] for r in rows),
                  "expected_above_by_chance": 0.025 * sum(not r["identical"] for r in rows),
                  "above_list": [f"{r['dataset']} lambda {r['lambda']:g} {r['policy']} {r['diff']:+.3f} "
                                 f"[{r['ci'][0]:+.3f}, {r['ci'][1]:+.3f}]" for r in above],
                  "rows": rows}
    cf = json.loads((REPO / "results" / "cost_frontier" / "results.json").read_text())
    n = up = 0
    for ds in DATASETS:
        for L, row in cf[ds]["lambda_table"].items():
            for k in ("pomdp-exact", "progress-exact", "pomdp-qmdp", "progress-qmdp"):
                n += 1
                up += row[k]["vs_best_baseline"][0] > 0
    out["cost_frontier_lambda_table"] = {"intervals": n, "above": up}
    return out


# --- why: detectability and the stopping threshold ------------------------------------------

def auc(scores: list, labels: list) -> float | None:
    pos = [s for s, y in zip(scores, labels) if y]
    neg = [s for s, y in zip(scores, labels) if not y]
    if not pos or not neg:
        return None
    return mean((p > n) + 0.5 * (p == n) for p in pos for n in neg)


def auc_ci(rows: list, key: str, target: str, n: int = N_BOOT, seed: int = SEED) -> dict:
    """AUC over the rows and a 95% interval resampling tasks (a task's points move together)."""
    by = defaultdict(list)
    for r in rows:
        by[r["task"]].append(r)
    tasks = sorted(by)
    a = auc([r[key] for r in rows], [r[target] for r in rows])
    rng, draws = random.Random(seed), []
    for _ in range(n):
        sample = [r for _ in tasks for r in by[rng.choice(tasks)]]
        v = auc([r[key] for r in sample], [r[target] for r in sample])
        if v is not None:
            draws.append(v)
    draws.sort()
    ci = [draws[int(0.025 * len(draws))], draws[int(0.975 * len(draws)) - 1]] if len(draws) >= 100 else None
    return {"auc": a, "ci": ci, "points": len(rows), "positives": sum(r[target] for r in rows),
            "tasks": len(tasks), "valid_draws": len(draws)}


DETECT_FEATURES = {"done": ("visible", "check", "momentum", "pos"),
                   "fail": ("submitted", "visible", "check", "momentum", "pos")}
# fixed signals, oriented before looking: a higher score means "done" / "continuing will fail"
FIXED_SIGNALS = {
    "done": {"visible tests pass": lambda f: {"True": 1.0, "no_tests": 0.5, "False": 0.0}[f["visible"]],
             "agent's last check passed": lambda f: {"passed": 1.0, "none": 0.5, "failed": 0.0}[f["check"]]},
    "fail": {"agent submitted (not done)": lambda f: float(f["submitted"]),
             "visible tests fail": lambda f: {"False": 1.0, "no_tests": 0.5, "True": 0.0}[f["visible"]],
             "agent's last check failed": lambda f: {"failed": 1.0, "none": 0.5, "passed": 0.0}[f["check"]],
             "looping": lambda f: float(f["momentum"] == "looping")}}


def _obs(p: vm.Pt, target: str) -> dict:
    f = {**p.f, "pos": "first" if p.first else "later"}
    return {k: f[k] for k in DETECT_FEATURES[target]}


def detect_rows(name: str) -> list[dict]:
    """Every decision point with the targets: done (stopping passes), and fail (continuing to
    the end from here, i.e. always-continue's final branches, passes in < half the repeats)."""
    d, rows = data(name), []
    for t, (pts, ps) in d["items"].items():
        ac = next(p for p in ps if p.action == "continue" and p.last)
        for p in pts:
            rows.append({"task": t, "label": p.label, "pt": p, "done": p.done, "fail": mean(ac.ys) < 0.5,
                         "ac_success": mean(ac.ys), "remaining": ac.cost - p.f["cost"],
                         "unsubmitted": not p.f["submitted"] and p.f["kind"] != "early_exit"})
    return rows


def population(rows: list, target: str) -> list:
    return [r for r in rows if r["unsubmitted"]] if target == "done" else [r for r in rows if not r["done"]]


def nb_scores(train: list, test: list, target: str) -> list[float]:
    nb = vm.NB([(r[target], "all", _obs(r["pt"], target)) for r in train], (True, False))
    prior = vm._norm({s: vm.A_NB + sum(r[target] == s for r in train) for s in (True, False)})
    return [vm._norm({s: prior[s] * nb.lik(s, "all", _obs(r["pt"], target)) for s in (True, False)})[True] for r in test]


def detect_section(name: str) -> dict:
    sp, rows = spec(name), detect_rows(name)
    out = {}
    for target in ("done", "fail"):
        pop = population(rows, target)
        if sp["train"] is None:      # leave one task out
            for r in pop:
                r[f"loo_{target}"] = nb_scores([x for x in pop if x["task"] != r["task"]], [r], target)[0]
            mode = "leave-one-task-out"
        else:                        # fitted on the dev set
            tr = population(detect_rows(sp["train"]), target)
            for r, s in zip(pop, nb_scores(tr, pop, target)):
                r[f"loo_{target}"] = s
            mode = f"fitted on {sp['train']}"
        for r, s in zip(pop, nb_scores(pop, pop, target)):
            r[f"ins_{target}"] = s
        res = {"mode": mode, "features": list(DETECT_FEATURES[target]),
               "nb_out_of_sample": auc_ci(pop, f"loo_{target}", target),
               "nb_in_sample": auc_ci(pop, f"ins_{target}", target), "fixed": {}}
        for sig, fn in FIXED_SIGNALS[target].items():
            for r in pop:
                r["_sig"] = fn(r["pt"].f)
            res["fixed"][sig] = auc_ci(pop, "_sig", target)
        out[target] = res
    out["threshold"] = threshold_section(rows)
    return out


def threshold_section(rows: list) -> dict:
    """At an unsubmitted decision point, stop now vs. continue to the end:
       stop      = P(done)
       continue  = P(done) s_D + (1 - P(done)) s_N - lambda c
    (s_D, s_N: always-continue's success from here at done / not-done points; c: its mean
    remaining $). Stop pays iff P(done) >= p* = (s_N - lambda c) / (1 - s_D + s_N).
    Continuing also keeps the option to stop at the next point, so the real threshold is at
    least p*. Rates are measured on this dataset's unsubmitted points (in-sample)."""
    pop = population(rows, "done")
    done, nd = [r for r in pop if r["done"]], [r for r in pop if not r["done"]]
    if not pop:
        return {"points": 0}
    s_D = mean(r["ac_success"] for r in done) if done else None
    s_N = mean(r["ac_success"] for r in nd) if nd else None
    c = mean(r["remaining"] for r in pop)
    cells = defaultdict(list)
    for r in pop:
        cells[(r["pt"].f["visible"], r["pt"].f["check"])].append(r["done"])
    big = {k: v for k, v in cells.items() if len(v) >= 3}
    best = max(big, key=lambda k: (mean(big[k]), len(big[k]))) if big else None
    out = {"points": len(pop), "done": len(done), "base_rate": len(done) / len(pop), "s_D": s_D, "s_N": s_N,
           "mean_remaining_usd": c, "best_cell": None, "by_lambda": {}}
    if best:
        out["best_cell"] = {"visible": best[0], "check": best[1], "done": sum(big[best]), "points": len(big[best])}
    for lam in LAMBDAS:
        if s_D is None or s_N is None:
            p_star = None
        else:
            den = 1 - s_D + s_N
            p_star = min(1.0, max(0.0, (s_N - lam * c) / den)) if den > 0 else (1.0 if s_N - lam * c > 0 else 0.0)
        row = {"p_star": p_star}
        if p_star is not None and "loo_done" in pop[0]:
            over = [r for r in pop if r["loo_done"] >= p_star]
            row.update(above=len(over), above_done=sum(r["done"] for r in over))
        out["by_lambda"][str(lam)] = row
    return out


# --- reproduction ----------------------------------------------------------------------------

def _close(a, b) -> bool:
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def reproduce(name: str, pols: dict, orc: dict, bound: dict) -> dict:
    """Compare with the committed reports; return {"checked": n, "errors": [...]}."""
    errs, n = [], 0

    def cmp(what, mine, theirs):
        nonlocal n
        n += 1
        if not _close(mine, theirs):
            errs.append(f"{name} {what}: {mine} != {theirs}")

    def summ(pn, L):
        e = pols[pn]["by_lambda"][L]
        return e["success"], e["cost"]

    rep = _report(name)["sweep"]
    for lam in LAMBDAS:
        L = str(lam)
        row = rep[L]
        if row["best_baseline"] != bound["all"][L]["best_baseline"]:
            errs.append(f"{name} lambda={L}: best baseline {bound['all'][L]['best_baseline']} != progress report {row['best_baseline']}")
        n += 1
        for b, s in row["baselines"].items():
            cmp(f"progress lambda={L} {b} success", summ(b, L)[0], s["success_fixed"])
            cmp(f"progress lambda={L} {b} cost", summ(b, L)[1], s["cost_usd"])
        ins = orc["all"][L]["in_sample"]
        cmp(f"progress lambda={L} oracle success", mean(v[0] for v in ins.values()), row["oracle"]["success_fixed"])
        cmp(f"progress lambda={L} oracle cost", mean(v[1] for v in ins.values()), row["oracle"]["cost_usd"])
        for mine, theirs in (("pomdp-exact", "old-pomdp-exact"), ("progress-exact", "progress-exact"),
                             ("progress-qmdp", "progress-qmdp")):
            cmp(f"progress lambda={L} {theirs} success", summ(mine, L)[0], row[theirs]["summary"]["success_fixed"])
            cmp(f"progress lambda={L} {theirs} cost", summ(mine, L)[1], row[theirs]["summary"]["cost_usd"])
        B = row["best_baseline"]
        for k in ("progress-exact", "progress-qmdp"):
            ci = paired_ci(rewards(pols[k]["by_lambda"][L]["per_task"], lam), rewards(pols[B]["by_lambda"][L]["per_task"], lam))
            for a, b in zip(ci, row[k]["vs_best_baseline"]):
                cmp(f"progress lambda={L} {k} interval vs best baseline", a, b)
    # Datasets outside the committed cost_frontier / headroom results (DeepSWE, Dec 1) skip those checks.
    cf = json.loads((REPO / "results" / "cost_frontier" / "results.json").read_text()).get(name)
    if cf is not None:
        for b, s in cf["baselines"].items():
            cmp(f"cost_frontier {b} success", summ(b, "0.0")[0], s["success_fixed"])
            cmp(f"cost_frontier {b} cost", summ(b, "0.0")[1], s["cost_usd"])
        for k in ("pomdp-exact", "pomdp-qmdp", "progress-exact", "progress-qmdp"):
            for lam in LAMBDAS:
                L = str(lam)
                cmp(f"cost_frontier {k} lambda={L} success", summ(k, L)[0], cf["fitted"][k][L]["success_fixed"])
                cmp(f"cost_frontier {k} lambda={L} cost", summ(k, L)[1], cf["fitted"][k][L]["cost_usd"])
        for L, row in cf["lambda_table"].items():
            if float(L) not in LAMBDAS:
                continue
            lam = float(L)
            if row["best_baseline"] != bound["all"][L]["best_baseline"]:
                errs.append(f"{name} lambda={L}: best baseline {bound['all'][L]['best_baseline']} != cost_frontier {row['best_baseline']}")
            n += 1
            cmp(f"cost_frontier lambda={L} best baseline reward", bound["all"][L]["B"], row["best_baseline_reward"])
            cmp(f"cost_frontier lambda={L} always-continue reward", bound["all"][L]["AC"], row["baselines"]["always-continue"])
            cmp(f"cost_frontier lambda={L} oracle reward", bound["all"][L]["in_sample"], row["oracle"])
            for k in ("pomdp-exact", "pomdp-qmdp"):
                ci = paired_ci(rewards(pols[k]["by_lambda"][L]["per_task"], lam),
                               rewards(pols[row["best_baseline"]]["by_lambda"][L]["per_task"], lam))
                for a, b in zip(ci, row[k]["vs_best_baseline"]):
                    cmp(f"cost_frontier lambda={L} {k} interval vs best baseline", a, b)
    h = json.loads((REPO / "results" / "headroom" / "results.json").read_text())["headroom"].get(name)
    if h is not None:
        h = h["means"]
        cmp("headroom always-continue (lambda 0)", bound["all"]["0.0"]["AC"], h["always_continue"])
        cmp("headroom in-sample oracle (lambda 0)", bound["all"]["0.0"]["in_sample"], h["oracle_in_sample"])
        cmp("headroom cross-fit oracle (lambda 0)", bound["all"]["0.0"]["cross_fit"], h["oracle_cross_fit"])
    # the in-sample oracle here equals policies.pomdp.oracle task by task
    d = data(name)
    for lam in LAMBDAS:
        ref = pomdp.oracle(d["episodes"], lam, d["actions"])["per_task"]
        for t, v in orc["all"][str(lam)]["in_sample"].items():
            cmp(f"pomdp.oracle lambda={lam} {t} reward", v[0] - lam * v[1],
                ref[t]["success_fixed"] - lam * ref[t]["cost_usd"])
    return {"checked": n, "errors": errs}


# --- driver ------------------------------------------------------------------------------------

def run_dataset(name: str) -> dict:
    d = data(name)
    pols = evaluate_policies(name)
    orc = oracles(name)
    bound = bound_section(pols, orc)
    res = {"spec": spec(name), "glob": d["glob"], "tasks": len(d["episodes"]), "actions": list(d["actions"]),
           "decision_points": sum(len(v[0]) for v in d["items"].values()),
           "state_counts": dict(Counter(p.state for v in d["items"].values() for p in v[0])),
           "policies": pols, "oracles": orc, "bound": bound, "voi": voi_section(pols, orc),
           "detect": detect_section(name)}
    res["reproduction"] = reproduce(name, pols, orc, bound)
    return res


def run(names=DATASETS) -> dict:
    all_res = {n: run_dataset(n) for n in names}
    errs = [e for r in all_res.values() for e in r["reproduction"]["errors"]]
    if errs:
        raise AssertionError("results differ from the committed reports:\n  " + "\n  ".join(errs))
    out = {"lambdas": list(LAMBDAS), "datasets": all_res}
    if tuple(names) == DATASETS:
        out["tally"] = tally_section(all_res)
    return out


# --- report ------------------------------------------------------------------------------------

def f3(x) -> str:
    return "-" if x is None else f"{x:+.3f}"


def ci3(d: dict) -> str:
    return f"{d['value']:+.3f} [{d['ci'][0]:+.3f}, {d['ci'][1]:+.3f}]"


def pct(x) -> str:
    return "-" if x is None else f"{100 * x:.0f}%"


def auc_s(a: dict) -> str:
    if a["auc"] is None:
        return f"- ({a['positives']}/{a['points']})"
    ci = f" [{a['ci'][0]:.2f}, {a['ci'][1]:.2f}]" if a["ci"] else ""
    return f"{a['auc']:.2f}{ci} ({a['positives']}/{a['points']})"


def dumps(res: dict) -> str:
    """JSON with indent 1, but every list of plain values on one line (per-task [success, cost])."""
    text = json.dumps(res, indent=1, default=str)
    return re.sub(r"\[\n\s*([^\[\]{}]*?)\n\s*\]", lambda m: "[" + " ".join(m.group(1).split()) + "]", text)


def write(res: dict, out: Path) -> None:
    """results.json, and REPORT.md rendered from what was written (so the two cannot disagree)."""
    out.mkdir(parents=True, exist_ok=True)
    text = dumps(res)
    (out / "results.json").write_text(text)
    (out / "REPORT.md").write_text(render(json.loads(text)))


def render(res: dict) -> str:
    D = res["datasets"]
    H = str(HEADLINE_LAMBDA)
    nchk = sum(r["reproduction"]["checked"] for r in D.values())
    L = ["# Value of information vs. value of action", "",
         "AI-generated (Claude). Written by `" + COMMAND + "` (run from the repo root) from committed run data only; "
         "no model calls. Every number below is printed by that script, and `results.json` holds them with the per-task values.",
         "",
         f"Reproduction: before writing, the script recomputed always-continue, the in-sample oracle, the best baseline, "
         f"every baseline, both POMDPs and the progress POMDP and compared {nchk} numbers with `results/progress/*/results.json`, "
         "`results/cost_frontier/results.json` and `results/headroom/results.json` (lambda 0); it stops if any differs. None did.",
         "",
         "Scoring is `policies.evaluate.rollout`'s: reward per task = held-out success - lambda x $ per task (mean over a branch's "
         "repeats), averaged over tasks. Fitted policies are leave-one-task-out on the dev sets and fitted on the dev set for the "
         "held-out sets. Brackets are paired 95% bootstrap intervals over tasks (2,000 draws, seed 238). "
         "Action sets: **recovery** = continue + reset_context / rollback / restart / restart_full (no stop); "
         "**stop** = continue + stop; **all** = every action.", "",
         "| Dataset | Runs | Tasks | Decision points | States (done / partial / none / broken) | Fitted |",
         "|---|---|---:|---:|---|---|"]
    for n, r in D.items():
        sc = r["state_counts"]
        fit = "leave-one-task-out" if r["spec"]["train"] is None else f"on {r['spec']['train']}"
        L.append(f"| {n} | `{r['glob']}` | {r['tasks']} | {r['decision_points']} | "
                 f"{sc.get('done', 0)} / {sc.get('partial', 0)} / {sc.get('none', 0)} / {sc.get('broken', 0)} | {fit} |")

    # headline
    L += ["", "## Headline", "",
          "Gains in reward over always-continue [95%]. **Perfect info** = value of perfect state information: the progress-state "
          "POMDP's model acting on the true state (section 2), fitted as above; after the semicolon, the in-sample cap (the best "
          "state -> action map chosen and scored on the same tasks; optimistic). Recovery = actions continue, reset_context, "
          f"rollback, restart, restart_full; stopping = continue, stop. Recovery at lambda 0 (success only) and {HEADLINE_LAMBDA:g}; "
          f"stopping at lambda {HEADLINE_LAMBDA:g} (at lambda 0 stopping cannot gain: continuing from a done point never failed "
          "here). **Best observable** = the highest-reward stop-only policy a controller could run (baselines, POMDPs, alternative "
          "formulations; picked in-sample, so optimistic). **Share** = its gain / the perfect-info stopping gain, shown only when "
          f"that gain is at least {SHARE_MIN:g} with its interval above 0; after the slash, the same for the best stop-only "
          "baseline (fewer candidates, less selection).", "",
          f"| Dataset | perfect info, recovery, lambda 0 | perfect info, recovery, lambda {HEADLINE_LAMBDA:g} | "
          f"perfect info, stopping, lambda {HEADLINE_LAMBDA:g} | best observable stop policy, lambda {HEADLINE_LAMBDA:g} | "
          "share captured: best observable / best baseline |",
          "|---|---|---|---|---|---:|"]
    cap = lambda v: f"{ci3(v['true_state'])}; cap {v['state_map_in_sample']['value']:+.3f}"
    for n, r in D.items():
        v = r["voi"]
        bo = v["stop"][H]["best_observable"]
        L.append(f"| {n} | {cap(v['recovery']['0.0'])} | {cap(v['recovery'][H])} | "
                 f"{cap(v['stop'][H])} | {bo['name']} {ci3(bo)} | {pct(v['stop'][H]['share_captured'])} / "
                 f"{pct(v['stop'][H]['share_captured_by_best_baseline'])} |")
    rec0 = [r["voi"]["recovery"]["0.0"]["true_state"] for r in D.values()]
    stp = [r["voi"]["stop"][H]["true_state"] for r in D.values()]
    obs = [r["voi"]["stop"][H]["best_observable"] for r in D.values()]
    L += ["", f"Counts over the {len(D)} datasets, from the table:", "",
          f"- Perfect info for recovery at lambda 0: gain <= 0 on {sum(x['value'] <= TOL for x in rec0)}; interval above 0 on "
          f"{sum(x['ci'][0] > 0 for x in rec0)}.",
          f"- Perfect info for stopping at lambda {HEADLINE_LAMBDA:g}: interval above 0 on {sum(x['ci'][0] > 0 for x in stp)}. "
          f"Best observable stop-only policy: interval above 0 on {sum(x['ci'][0] > 0 for x in obs)}."]
    if "nov25-heldout" in D:
        th = D["nov25-heldout"]["detect"]["threshold"]
        L.append(f"- nov25-heldout: {th['done']} of its {th['points']} unsubmitted decision points are done, so stopping at done "
                 "points has little to save there; fixed-stop gains by stopping tasks that fail anyway, which the dev-fitted "
                 "perfect-state policy does not do (no share shown).")

    # 1. bound
    L += ["", "## 1. Bound on any policy over these decision points and actions", "",
          "**Argument.** Every policy evaluated with `policies.evaluate.rollout` (any POMDP formulation, any observation model, "
          "belief or not, fitted on anything, deterministic or randomized) ends each episode in exactly one plan: continue along "
          "the base trajectory to decision point i, then take one action a there. Its score on a task is that plan's mean reward "
          "over the recorded repeats. The in-sample oracle takes, per task, the plan with the highest mean reward, so no policy "
          "over these decision points and actions can score above it on these data. Restricting the plans to an action set "
          "bounds every policy that only uses that set. The script checks the bound against every policy it evaluates "
          "(column 'checked').", "",
          "**Caveats.** (a) The in-sample oracle is optimistic: it picks the best of up to 9 plans per task on 3 noisy repeats. "
          "The cross-fit oracle (choose on 2 repeats, score on the third, 3 folds; stop has one outcome and is used in every fold) "
          "removes that selection bias but is pessimistic: it chooses on 2 repeats instead of 3. It can never exceed the in-sample "
          "oracle (proof in `policies/voi_models.oracle_cross_fit`; checked per task). The true headroom is plausibly between them, "
          "but neither is a strict bound on it. (b) The best baseline is chosen in-sample among 12 baselines (as in the progress "
          "reports), which makes the room look smaller. (c) It bounds only these decision points (steps 10/20 and the agent's "
          "submit/exit), one recovery per episode and these 10-step branches; a finer schedule or other actions are not bounded.",
          ""]
    for s in SETS:
        L += [f"### Action set: {s}", "",
              "| Dataset | lambda | always-continue | best baseline in set | in-sample oracle | cross-fit oracle | "
              "in-sample - best [95%] | cross-fit - best [95%] | checked: policies / max(policy - oracle) |",
              "|---|---:|---:|---|---:|---:|---|---|---|"]
        for n, r in D.items():
            for lam in LAMBDAS:
                b = r["bound"][s][str(lam)]
                L.append(f"| {n} | {lam:g} | {b['AC']:.3f} | {b['best_baseline']} {b['B']:.3f} | {b['in_sample']:.3f} | "
                         f"{b['cross_fit']:.3f} | {ci3(b['in_sample_minus_B'])} | {ci3(b['cross_fit_minus_B'])} | "
                         f"{b['policies_checked']} / {b['max_policy_minus_in_sample']:+.3f} |")
        L.append("")
    worst_cf = max(r["bound"][s][str(lam)]["cross_fit_minus_in_sample_max"] for r in D.values() for s in SETS for lam in LAMBDAS)
    worst_pol = max(r["bound"][s][str(lam)]["max_policy_minus_in_sample"] for r in D.values() for s in SETS for lam in LAMBDAS)
    L += [f"Checks over every dataset, action set and lambda: max over tasks of (cross-fit - in-sample oracle) = {worst_cf:+.1e}; "
          f"max over policies and tasks of (policy - in-sample oracle of its set) = {worst_pol:+.1e} (rounding).", ""]

    # 2. perfect state
    L += ["## 2. Value of perfect state information", "",
          "The state at a decision point is how far the code is, from the held-out tests on the current files "
          "(`policies.progress.state_of`): done, partial, none, broken. It is information about the present, not about outcomes. "
          "Policies (gain over always-continue):", "",
          "- **true-state**: the progress-state POMDP's model (`policies.progress.fit`: P(done at the end | state, action), "
          "transitions, costs; same smoothing and tie order as progress-exact), fitted on the training tasks with the actions "
          "of the set, acting on the true state instead of a belief. The difference to progress-exact[set] in section 3 is the "
          "value of seeing the state instead of the run-time signals.",
          "- **state-map**: the best map from (position, state history) to an action on the training tasks (model-free).",
          "- **state-map in-sample**: the same map fitted and scored on the same tasks: a cap on any policy that sees only the "
          "true state on these data (optimistic).",
          "- **stop at first done** (stop set only): stop at the first done decision point, else always-continue. No fitting.",
          "- The cross-fit and in-sample oracles (perfect outcome information) for comparison.", ""]
    for s in SETS:
        extra = " | stop at first done" if s == "stop" else ""
        L += [f"### Action set: {s}", "",
              f"| Dataset | lambda | always-continue | best baseline in set (no state) | true-state (fitted) | state-map (fitted) | "
              f"state-map in-sample{extra} | cross-fit oracle | in-sample oracle |",
              "|---|---:|---:|---|---|---|---|" + ("---|" if s == "stop" else "") + "---|---|"]
        for n, r in D.items():
            for lam in LAMBDAS:
                v = r["voi"][s][str(lam)]
                ex = f" | {ci3(v['stop_at_first_done'])}" if s == "stop" else ""
                L.append(f"| {n} | {lam:g} | {v['AC']:.3f} | {v['best_baseline']['name']} {ci3(v['best_baseline'])} | "
                         f"{ci3(v['true_state'])} | {ci3(v['state_map'])} | "
                         f"{ci3(v['state_map_in_sample'])}{ex} | {ci3(v['oracle_cross_fit'])} | {ci3(v['oracle_in_sample'])} |")
        L.append("")
    L += ["At lambda >= 30 a baseline that uses no state (fixed-stop, or the naive visible-pass stop) already gets much of the "
          "gain; compare the best-baseline column. The value of information is therefore read at lambda <= 10. A recovery-only policy can also "
          "gain at lambda > 0 by ending a done run with a cheaper branch (reset_context@done in the choices below); that is "
          "stopping value, not recovery.", "",
          f"true-state choices (terminal action @ state at that point, tasks), lambda 0 and {HEADLINE_LAMBDA:g}:", ""]
    for n, r in D.items():
        for s in SETS:
            c0, c1 = r["voi"][s]["0.0"]["true_state_choices"], r["voi"][s][H]["true_state_choices"]
            L.append(f"- {n}, {s}: lambda 0: " + ", ".join(f"{k} {v}" for k, v in c0.items())
                     + f"; lambda {HEADLINE_LAMBDA:g}: " + ", ".join(f"{k} {v}" for k, v in c1.items()))
    L.append("")

    # 3. observable
    L += ["## 3. Value of the observable information", "",
          "Best observable policy per action set = the highest mean reward among the baselines and the policies a controller "
          "could run: pomdp-exact/qmdp (`policies/pomdp.py`), progress-exact/qmdp (`policies/progress.py`), progress-exact "
          "fitted with only the set's actions, and six alternative formulations (below). It is picked in-sample among about "
          "20 policies, so its gain is optimistic. Share captured = its gain over always-continue / the true-state gain "
          "(only when the true-state gain is at least "
          f"{SHARE_MIN:g} with its interval above 0; above 100% means an observable policy beat the fitted perfect-state one).", "",
          "| Dataset | lambda | set | best baseline in set: gain [95%] | best observable: gain [95%] | true-state gain | share captured |",
          "|---|---:|---|---|---|---:|---:|"]
    for n, r in D.items():
        for lam in LAMBDAS:
            for s in SETS:
                v = r["voi"][s][str(lam)]
                L.append(f"| {n} | {lam:g} | {s} | {v['best_baseline']['name']} {ci3(v['best_baseline'])} | "
                         f"{v['best_observable']['name']} {ci3(v['best_observable'])} | {v['true_state']['value']:+.3f} | "
                         f"{pct(v['share_captured'])} |")
    L += ["", "Alternative formulations (exploratory script of Nov 30, specified before their results were seen; ported "
          "to `policies/voi_models.py`):", "",
          "- **stopNB / stopNB-rich / stopNB-seg**: hidden {done, not done}; actions {continue, stop}; naive-Bayes observations "
          "(submitted, visible, check, momentum, kind; -rich adds step, spend and failing-command-rate tertiles and whether any "
          "test ran; -seg adds what changed since the previous point); counted transitions; exact two-level backward induction.",
          "- **fqi-stop / fqi-full**: fitted Q iteration (ridge, alpha 2) on 23 run-time features; stop-only / every action.",
          "- **tasktype**: a static hidden task type (early-done, recover, continue-ok, hopeless) from each training task's "
          "outcome profile; naive-Bayes observations incl. spend and failing-command-rate tertiles; every action.", "",
          "Every observable policy minus the best baseline (all actions) [95%]:", ""]
    L += ["| Dataset | lambda | best baseline | " + " | ".join(OBSERVABLE) + " |", "|---|---:|---|" + "---|" * len(OBSERVABLE)]
    rows_by = defaultdict(dict)
    for row in res.get("tally", {}).get("observable", {}).get("rows", []):
        rows_by[(row["dataset"], row["lambda"])][row["policy"]] = row
    for n, r in D.items():
        for lam in LAMBDAS:
            cells = rows_by.get((n, lam), {})
            if not cells:
                continue
            B = r["bound"]["all"][str(lam)]
            L.append(f"| {n} | {lam:g} | {B['best_baseline']} {B['B']:.3f} | " + " | ".join(
                f"{cells[p]['diff']:+.3f} [{cells[p]['ci'][0]:+.3f}, {cells[p]['ci'][1]:+.3f}]" for p in OBSERVABLE) + " |")
    L.append("")

    # 4. why
    L += ["## 4. Why: what the run-time signals can detect", "",
          "Two targets. **done** at the decision points where the agent has not submitted and not exited early (where accept-submit "
          "and the primary stop baseline do not stop): stopping there passes the held-out tests. **continuing fails** at the "
          "not-done decision points: always-continue's final branches from here pass in fewer than half the repeats.", "",
          "Scores: a naive-Bayes classifier on the run-time signals (done: visible, check, momentum, position; fail: also "
          "submitted), fitted leave-one-task-out on dev sets and on the dev set for held-out sets; the same fitted in-sample "
          "(optimistic); and single signals with their direction fixed in advance (no fitting). AUC with a 95% interval "
          "resampling tasks; in brackets after it, positives / points. Leave-one-out AUC on small samples is biased below 0.5 "
          "when there is no signal (removing a task shifts the fitted rates against it), so read values near or below 0.5 as "
          "'no detectable signal', not as a reversed one; the in-sample AUC is the optimistic end.", ""]
    for target, title in (("done", "done, at unsubmitted points"), ("fail", "continuing fails, at not-done points")):
        sigs = list(FIXED_SIGNALS[target])
        L += [f"### Target: {title}", "",
              "| Dataset | fitted | NB out-of-sample | NB in-sample | " + " | ".join(sigs) + " |",
              "|---|---|---|---|" + "---|" * len(sigs)]
        for n, r in D.items():
            t = r["detect"][target]
            L.append(f"| {n} | {t['mode']} | {auc_s(t['nb_out_of_sample'])} | {auc_s(t['nb_in_sample'])} | "
                     + " | ".join(auc_s(t["fixed"][s]) for s in sigs) + " |")
        L.append("")
    L += ["### The stopping threshold", "",
          "At an unsubmitted point, stopping now earns P(done); continuing to the end earns P(done) s_D + (1 - P(done)) s_N - "
          "lambda c, where s_D and s_N are always-continue's success from done and not-done points and c its mean remaining $. "
          "So stopping pays only if P(done) >= p* = (s_N - lambda c) / (1 - s_D + s_N). Continuing also keeps the option to "
          "stop at the next point, so the real threshold is at least p*. s_D, s_N and c are measured on the dataset's own "
          "unsubmitted points. 'Above p*' = unsubmitted points whose out-of-sample naive-Bayes P(done) is at least p* (done "
          "among them). Best cell = the (visible, check) cell with at least 3 points and the highest done rate (in-sample).", "",
          "| Dataset | points (done) | base rate | s_D | s_N | c ($) | best cell: done / points | "
          + " | ".join(f"p* at lambda {lam:g} (above p*: done/n)" for lam in LAMBDAS) + " |",
          "|---|---|---:|---:|---:|---:|---|" + "---|" * len(LAMBDAS)]
    for n, r in D.items():
        t = r["detect"]["threshold"]
        if not t.get("points"):
            continue
        bc = t["best_cell"]
        cell = f"visible={bc['visible']}, check={bc['check']}: {bc['done']}/{bc['points']}" if bc else "-"
        cells = []
        for lam in LAMBDAS:
            x = t["by_lambda"][str(lam)]
            cells.append("-" if x["p_star"] is None else f"{x['p_star']:.2f} ({x.get('above_done', '-')}/{x.get('above', '-')})")
        f2 = lambda x: "-" if x is None else f"{x:.2f}"
        L.append(f"| {n} | {t['points']} ({t['done']}) | {t['base_rate']:.2f} | {f2(t['s_D'])} | {f2(t['s_N'])} | "
                 f"{t['mean_remaining_usd']:.4f} | {cell} | " + " | ".join(cells) + " |")
    L.append("")

    # 5. tally
    if "tally" in res:
        T = res["tally"]
        o, p = T["observable"], T["perfect_state_vs_always_continue"]
        L += ["## 5. Multiple comparisons", "",
              f"- Observable policies vs. the best baseline (section 3 table: {len(OBSERVABLE)} policies x {len(D)} datasets x "
              f"{len(LAMBDAS)} lambdas): {o['intervals']} intervals; {o['identical_on_every_task']} are identical to the best "
              f"baseline on every task (interval [0, 0]); of the other {o['not_identical']}, {o['above']} lie entirely above 0 and "
              f"{o['below']} entirely below 0. If no policy differed from the baseline, about {o['expected_above_by_chance']:.1f} "
              "would lie above 0 by chance (2.5% each).",
              "  Above 0: " + ("; ".join(o["above_list"]) if o["above_list"] else "none") + ".",
              f"- Perfect-state policies vs. always-continue (not deployable; section 2): {p['intervals']} intervals, "
              f"{p['above']} above 0, {p['below']} below 0, {p['identical_on_every_task']} identical on every task.",
              f"- For reference, `results/cost_frontier` section 4 reports {T['cost_frontier_lambda_table']['intervals']} POMDP-vs-best-"
              f"baseline intervals, {T['cost_frontier_lambda_table']['above']} above 0; the pomdp/progress rows here overlap with them "
              "at lambda 0, 10, 30, 100.", ""]

    # changes and caveats
    L += ["## Differences from the exploratory scripts (Nov 30)", "",
          "- The perfect-state policy is the progress-state POMDP's own fitted model acting on the true state, so it differs from "
          "progress-exact only in what it observes. The exploratory version used unsmoothed per-state mean rewards; it is kept "
          "here as a variant (state-map).",
          "- 'Stop at the first done point' needs no fitting; the exploratory summary called its interval leave-one-task-out and "
          "paired it with another policy's interval. Here each policy has its own interval.",
          "- Share captured compares policies with the same action set (a stop-only policy against the stop-only perfect-state "
          "value; the exploratory numerator was the best policy over all actions) and is not reported when the perfect-state "
          "gain is near 0 (the exploratory ratio was reported there too).",
          "- Room is measured against the best baseline in the same action set; the exploratory stop-only room was measured "
          "against the best baseline over all actions (fixed-restart_full on SWE-rebench held-out).",
          "- Detection AUCs are leave-one-task-out (or dev-fitted) with task-bootstrap intervals and are computed per dataset; the "
          "exploratory signal AUCs were neither fitted out of sample nor separated by dataset (pooling all five sets, held-out "
          "included, mixes datasets whose base rates differ). The exploratory 'done' classifier was trained on every decision "
          "point but scored only on unsubmitted ones; here it is trained on the population it scores.", "",
          "## Caveats", "",
          "- 24 dev tasks per set, 9 and 5 held-out tasks, 3 repeats per branch. Most intervals are wide.",
          "- The best baseline and the best observable policy are picked in-sample; the oracle rows are not policies.",
          "- The state is read from held-out tests on the current files; it is perfect information about progress, not a signal "
          "any controller here has.",
          "- Decision points are coarse (steps 10/20, submit/exit), one recovery per episode, a one-checkpoint rollback.",
          "- The threshold uses dataset-level averages of s_D, s_N and c; individual points differ.", ""]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    res = run()
    write(res, args.out)
    print(f"wrote {args.out}/REPORT.md, results.json")


if __name__ == "__main__":
    main()
