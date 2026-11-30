"""Action structure at equal step budget (Nov 30). Offline, no model calls. AI-generated (Claude).

    ~/.cache/cs238/venvs/harness/bin/python -m policies.structure    # -> results/structure/{REPORT.md,results.json}

Uses only committed run data, through the loaders the other reports use (policies.headroom.dataset,
policies.evaluate.Episode). Every number in REPORT.md is computed here; the script first checks that
its always-continue and oracle numbers reproduce results/progress/<dataset>/results.json (lambda 0),
that its per-state means reproduce the progress reports' success_by_state, and that its cross-fit
oracle reproduces results/headroom/results.json. It raises (and writes nothing) if any differs.

Step budgets (harness/run.py, harness/config/pilot.toml: cap 30, decision points at steps 10 and
20 plus any early submit/exit, 10-step branches). Every arm is defined by the steps it may take
after the decision point at step s:

  continue, reset_context, rollback, restart   10 steps ("10-step branch"). At a non-final point
                                               continue's repeat 0 is the base segment to the next
                                               point, which the base run was also given 10 steps for.
  restart_full                                 30 - s steps (reuses restart's samples when 30 - s <= 10)
  continue_to_end                              always-continue from this point: the base run to the
                                               last decision point L, then continue's 10-step branch
                                               there: (step_L - s) + 10 steps. Equal to restart_full's
                                               30 - s only when the base run reached step 20 (L = cp20).
                                               When the base run ended early (a submit at step < 20),
                                               restart_full gets 20 - step_L more steps.
  stop                                         0 steps.

So "10-step" comparisons are exactly budget-matched, and continue_to_end vs restart_full is
budget-matched only on "equal-horizon" points; elsewhere restart_full has the larger budget, which
favours it. Both are reported, labelled.

Sections:
 1. Work preservation: success by how much state an action discards (continue keeps files and
    history; reset_context keeps files; rollback keeps the previous checkpoint's files and history;
    restart keeps nothing), at 10 steps, and continue_to_end vs restart_full at the rest of the run;
    by progress state (policies.progress.state_of), per dataset and pooled.
 2. Harm from a solved state: at "done" points, how often each arm ends unsolved, with exact
    (Clopper-Pearson) one-sided 95% upper bounds.
 3. Environment natural experiment: swepro-hard (4k output, 2 CPUs) vs swepro-hard2 (32k, 6 CPUs),
    the same 24 tasks.
 4. Regime: P(stuck) x rescue rate per dataset; pooled rescue rate; which actions rescue.
 5. Data for docs/final_report/make_figures.py (state x action at equal budget, SWE-bench Pro 32k).

Intervals: bootstrap over tasks (2,000 resamples, seed 238). Pooled numbers resample task ids, so
the same SWE-bench Pro task in swepro-hard and swepro-hard2 is one cluster.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean, median

from .baselines import AlwaysContinue
from .evaluate import Episode, _rows, evaluate, supplements_for
from .headroom import (DATASETS, ENV, all_fail, cross_fit, dataset, episode_category, failure_labels, in_sample,
                       is_continue, plans)
from .pomdp import oracle
from .progress import STATES, state_of

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "results" / "structure"
N_BOOT, SEED = 2000, 238
STEP_CAP, BRANCH_STEPS = 30, 10
TEN = ("continue", "reset_context", "rollback", "restart")      # 10-step arms, most state kept first
LADDER = (("continue", "reset_context"), ("reset_context", "rollback"), ("rollback", "restart"),
          ("continue", "rollback"), ("continue", "restart"))
MIN_TASKS = 3      # an interval from fewer tasks is degenerate; such cells are not called significant
RECOVERY = ("reset_context", "rollback", "restart", "restart_full")
ARMS = TEN + ("restart_full", "continue_to_end", "stop")
GROUPS = {"done": ("done",), "partial": ("partial",), "none": ("none",), "broken": ("broken",),
          "not_done": ("partial", "none", "broken"), "all": STATES}
POOLED = "pooled"
PAIR = ("swepro-hard", "swepro-hard2")      # same 24 tasks: 4k output / 2 CPUs vs 32k output / 6 CPUs
FIG_SET = "swepro-hard2"
KEEPS = {"continue": "files + history", "reset_context": "files", "rollback": "previous checkpoint's files + history",
         "restart": "nothing", "restart_full": "nothing", "continue_to_end": "files + history", "stop": "files"}


# --- per decision point ------------------------------------------------------------------------

@dataclass
class Point:
    dataset: str
    task: str
    run: str
    label: str
    kind: str
    i: int
    step: int
    first: bool
    last: bool
    last_label: str
    last_step: int
    state: str
    ys: dict = field(default_factory=dict)        # arm -> held-out success (0/1) per repeat
    budget: dict = field(default_factory=dict)    # arm -> steps the arm may take after this point
    steps: dict = field(default_factory=dict)     # arm -> mean steps actually taken (None if unknown)

    def v(self, arm: str) -> float:
        return mean(self.ys[arm])

    @property
    def equal_horizon(self) -> bool:
        return self.budget["continue_to_end"] == self.budget["restart_full"]


def _budget(arm: str, step: int, step_cap: int = STEP_CAP, branch: int = BRANCH_STEPS) -> int:
    if arm == "stop":
        return 0
    if arm == "restart_full":
        return step_cap - step if step_cap - step > branch else branch
    return branch


def points_of(name: str, ep: Episode, sup_dirs=()) -> list[Point]:
    """One Point per decision point of the episode, with every arm's repeats and step budget."""
    manifest = json.loads((ep.run_dir / "manifest.json").read_text())
    sched = manifest["schedule"]
    cap, branch = sched["step_cap"], sched.get("branch_steps", BRANCH_STEPS)
    if (cap, branch) != (STEP_CAP, BRANCH_STEPS):
        raise ValueError(f"{ep.run_dir}: schedule {cap}/{branch} is not {STEP_CAP}/{BRANCH_STEPS}")
    rows = _rows(ep.run_dir)
    for s in sup_dirs:
        rows += _rows(Path(s))
    idx = {(r["decision_point"], r["action"], r["repeat"]): r for r in rows}
    state = {r["decision_point"]: state_of(r["heldout"]) for r in rows if r["action"] == "stop"}

    def taken(r: dict):
        ru = r.get("reused_from", "")
        if ru.startswith("restart repeat"):
            r = idx[(r["decision_point"], "restart", int(ru.split()[-1]))]
        return r.get("steps_taken")

    L = ep.checkpoints[-1]
    out = []
    for i, cp in enumerate(ep.checkpoints):
        lab, step = cp["label"], cp["step"]
        p = Point(name, ep.task_id, str(ep.run_dir), lab, cp.get("kind", "fixed"), i, step, i == 0,
                  i + 1 == len(ep.checkpoints), L["label"], L["step"], state[lab])
        for arm in ("continue", "reset_context", "rollback", "restart", "restart_full", "stop"):
            if (lab, arm) not in ep.outcomes or (arm == "rollback" and i == 0):   # rollback at the first point = restart
                continue
            p.ys[arm] = [float(o.success_fixed) for o in ep.outcomes[(lab, arm)]]
            p.budget[arm] = _budget(arm, step, cap, branch)
            reps = sorted((r for k, r in idx.items() if k[0] == lab and k[1] == arm), key=lambda r: r["repeat"])
            for r in reps:   # the recorded budget, where the harness wrote one, must agree
                if r.get("step_budget") is not None and r["step_budget"] != p.budget[arm]:
                    raise ValueError(f"{ep.run_dir} {lab} {arm}: step_budget {r['step_budget']} != {p.budget[arm]}")
            st = [taken(r) for r in reps]
            p.steps[arm] = mean(st) if st and all(x is not None for x in st) else (0.0 if arm == "stop" else None)
        p.ys["continue_to_end"] = [float(o.success_fixed) for o in ep.outcomes[(L["label"], "continue")]]
        p.budget["continue_to_end"] = (L["step"] - step) + branch
        out.append(p)
    lp = out[-1]
    for p in out:
        cs = lp.steps.get("continue")
        p.steps["continue_to_end"] = None if cs is None else (lp.step - p.step) + cs
    return out


def load_all(names=tuple(DATASETS)) -> dict:
    data = {}
    for n in names:
        ds = dataset(n)
        sup = DATASETS[n]["supplements"]
        pts = []
        for ep in ds["episodes"]:
            pts += points_of(n, ep, supplements_for(ep.run_dir, REPO / sup) if sup else ())
        data[n] = {**ds, "points": pts}
    return data


# --- statistics ----------------------------------------------------------------------------------

def _q(v: list, n: int) -> list:
    v = sorted(v)
    return [v[int(0.025 * n)], v[int(0.975 * n) - 1]]


def cluster_boot(items: list, n: int = N_BOOT, seed: int = SEED) -> list:
    """items: (cluster, value). 95% interval of the point-weighted mean, resampling clusters."""
    cl = defaultdict(list)
    for c, v in items:
        cl[c].append(v)
    keys = sorted(cl)
    rng = random.Random(seed)
    draws = []
    for _ in range(n):
        s = t = 0.0
        for _ in keys:
            vs = cl[rng.choice(keys)]
            s += sum(vs)
            t += len(vs)
        draws.append(s / t)
    return _q(draws, n)


def ratio_boot(items: list, n: int = N_BOOT, seed: int = SEED) -> list:
    """items: (cluster, numerator, denominator). 95% interval of sum(num) / sum(den)."""
    cl = defaultdict(lambda: [0.0, 0.0])
    for c, a, b in items:
        cl[c][0] += a
        cl[c][1] += b
    keys = sorted(cl)
    rng = random.Random(seed)
    draws = []
    for _ in range(n):
        a = b = 0.0
        for _ in keys:
            x = cl[rng.choice(keys)]
            a += x[0]
            b += x[1]
        draws.append(a / b if b else 0.0)
    return _q(draws, n)


def task_boot(d: dict, n: int = N_BOOT, seed: int = SEED) -> list:
    """95% interval of the mean of per-task values (tasks resampled, as policies.pomdp.paired_bootstrap)."""
    rng, tasks = random.Random(seed), sorted(d)
    return _q([mean(d[rng.choice(tasks)] for _ in tasks) for _ in range(n)], n)


def binom_cdf(k: int, n: int, p: float) -> float:
    return sum(math.comb(n, j) * p ** j * (1 - p) ** (n - j) for j in range(k + 1))


def cp_upper(k: int, n: int, alpha: float = 0.05) -> float:
    """Exact (Clopper-Pearson) one-sided upper confidence bound for k events in n trials."""
    if n == 0:
        return 1.0
    if k >= n:
        return 1.0
    lo, hi = k / n, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if binom_cdf(k, n, mid) > alpha:
            lo = mid
        else:
            hi = mid
    return hi


def sign_test(pos: int, neg: int) -> float:
    """Exact two-sided sign test (ties dropped)."""
    m = pos + neg
    if m == 0:
        return 1.0
    k = max(pos, neg)
    return min(1.0, 2 * sum(math.comb(m, j) for j in range(k, m + 1)) / 2 ** m)


def _ranks(v: list) -> list:
    order = sorted(range(len(v)), key=lambda i: v[i])
    r, i = [0.0] * len(v), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(x: list, y: list) -> dict:
    """Spearman rho and its exact one-sided permutation p (rho >= observed)."""
    def rho(a, b):
        ra, rb = _ranks(a), _ranks(b)
        ma, mb = mean(ra), mean(rb)
        num = sum((p - ma) * (q - mb) for p, q in zip(ra, rb))
        den = math.sqrt(sum((p - ma) ** 2 for p in ra) * sum((q - mb) ** 2 for q in rb))
        return num / den if den else 0.0
    r = rho(x, y)
    perms = list(itertools.permutations(y))
    hits = sum(rho(x, list(p)) >= r - 1e-12 for p in perms)
    return {"rho": r, "p_one_sided": hits / len(perms), "permutations": len(perms), "n": len(x)}


# --- 1. work preservation ------------------------------------------------------------------------

def paired(pts: list, a: str, b: str, keep=lambda p: True) -> dict | None:
    """Point-level comparison of arm a with arm b where both exist: mean(a) - mean(b)."""
    sel = [p for p in pts if a in p.ys and b in p.ys and keep(p)]
    if not sel:
        return None
    d = [p.v(a) - p.v(b) for p in sel]
    extra = [p.budget[b] - p.budget[a] for p in sel]
    return {"a": a, "b": b, "n": len(sel), "tasks": len({p.task for p in sel}),
            "mean_a": mean(p.v(a) for p in sel), "mean_b": mean(p.v(b) for p in sel), "diff": mean(d),
            "ci": cluster_boot([(p.task, x) for p, x in zip(sel, d)]),
            "a_better": sum(x > 1e-9 for x in d), "tie": sum(abs(x) <= 1e-9 for x in d),
            "b_better": sum(x < -1e-9 for x in d),
            "budget_a": sorted(set(p.budget[a] for p in sel)), "budget_b": sorted(set(p.budget[b] for p in sel)),
            "extra_steps_b": {"mean": mean(extra), "min": min(extra), "max": max(extra)}}


def monotone(pts: list) -> dict:
    """Share of points where success is ordered continue >= reset_context >= rollback >= restart
    (10-step arms present at the point; rollback is absent at the first point, where it is restart)."""
    ok = flat = 0
    for p in pts:
        v = [p.v(a) for a in TEN if a in p.ys]
        ok += all(v[k] >= v[k + 1] - 1e-9 for k in range(len(v) - 1))
        flat += max(v) - min(v) <= 1e-9      # every 10-step arm equal: monotone, but says nothing
    return {"points": len(pts), "monotone": ok, "share": ok / len(pts) if pts else None, "flat": flat,
            "informative": len(pts) - flat, "monotone_informative": ok - flat,
            "share_informative": (ok - flat) / (len(pts) - flat) if len(pts) > flat else None}


def arm_means(pts: list) -> dict:
    out = {}
    for a in ARMS:
        sel = [p for p in pts if a in p.ys]
        out[a] = {"n": len(sel), "mean": mean(p.v(a) for p in sel) if sel else None,
                  "ci": cluster_boot([(p.task, p.v(a)) for p in sel]) if sel else None,
                  "budget": (mean(p.budget[a] for p in sel) if sel else None),
                  "steps_taken": (mean(p.steps[a] for p in sel if p.steps.get(a) is not None)
                                  if any(p.steps.get(a) is not None for p in sel) else None)}
    return out


def preservation(pts: list) -> dict:
    out = {}
    for g, sts in GROUPS.items():
        sel = [p for p in pts if p.state in sts]
        if not sel:
            continue
        out[g] = {"points": len(sel), "tasks": len({p.task for p in sel}), "means": arm_means(sel),
                  "monotone": monotone(sel),
                  "ladder": {f"{a}-{b}": paired(sel, a, b) for a, b in LADDER},
                  # both arms run to the step cap (the base run reached step 20)
                  "rest_equal": paired(sel, "continue_to_end", "restart_full", lambda p: p.equal_horizon),
                  "rest_equal_nonfinal": paired(sel, "continue_to_end", "restart_full",
                                                lambda p: p.equal_horizon and not p.last),
                  "rest_longer_restart": paired(sel, "continue_to_end", "restart_full", lambda p: not p.equal_horizon),
                  "rest_all": paired(sel, "continue_to_end", "restart_full"),
                  "budget_effect": paired(sel, "restart_full", "restart", lambda p: p.budget["restart_full"] > BRANCH_STEPS)}
    return out


def violations(pres: dict) -> list:
    """Cells where an action that discards more state does better than one that keeps more."""
    out = []
    for ds, groups in pres.items():
        for g, r in groups.items():
            if g == "all":
                continue
            cells = [(k, v, "10-step") for k, v in r["ladder"].items()]
            cells += [("continue_to_end-restart_full", r["rest_equal"], "rest of run, equal horizon"),
                      ("continue_to_end-restart_full", r["rest_longer_restart"], "rest of run, restart_full longer")]
            for k, c, kind in cells:
                if c and c["diff"] < -1e-9:
                    out.append({"dataset": ds, "state": g, "comparison": k, "kind": kind, "n": c["n"],
                                "tasks": c["tasks"], "diff": c["diff"], "ci": c["ci"],
                                "excludes_zero": c["ci"][1] < 0 and c["tasks"] >= MIN_TASKS,
                                "degenerate": c["tasks"] < MIN_TASKS})
    return out


# --- 2. harm from a solved state -----------------------------------------------------------------

HARM_ARMS = ("continue", "continue_to_end", "reset_context", "rollback", "restart", "restart_full")


def harm(pts: list) -> dict:
    done = [p for p in pts if p.state == "done"]
    out = {"done_points": len(done), "tasks": len({p.task for p in done})}
    for a in HARM_ARMS:
        sel = [p for p in done if a in p.ys]
        if a == "continue_to_end":   # one entry per base run (its first done point): later points share the repeats
            seen, first = set(), []
            for p in sorted(sel, key=lambda p: (p.run, p.i)):
                if p.run not in seen:
                    seen.add(p.run)
                    first.append(p)
            sel = first
        n = sum(len(p.ys[a]) for p in sel)
        k = int(round(sum(1 - y for p in sel for y in p.ys[a])))
        kp = sum(any(y < 1 for y in p.ys[a]) for p in sel)
        kt = len({p.task for p in sel if any(y < 1 for y in p.ys[a])})
        out[a] = {"samples": n, "unsolved": k, "rate": k / n if n else None, "upper95": cp_upper(k, n),
                  "points": len(sel), "points_any_unsolved": kp, "points_upper95": cp_upper(kp, len(sel)),
                  "tasks": len({p.task for p in sel}), "tasks_any_unsolved": kt,
                  "budget": sorted(set(p.budget[a] for p in sel))}
    return out


# --- 3 and 4. task-level plans -------------------------------------------------------------------

def rec_keep(p) -> bool:
    return is_continue(p) or p.action in RECOVERY


def stop_keep(p) -> bool:
    return is_continue(p) or p.action == "stop"


def task_rows(ds: dict) -> dict:
    """Per task (one episode each): always-continue, oracles, recovery and stop gains, fold attribution."""
    out = {}
    for ep in ds["episodes"]:
        ps = plans(ep, ds["actions"])
        byname = {p.name: p for p in ps}
        ac = next(p for p in ps if is_continue(p))
        cf_all = cross_fit(ps)                                  # headroom's cross-fit oracle (ties -> cheaper)
        cf_rec = cross_fit(ps, rec_keep, prefer_continue=True)  # recovery-only, ties -> continue
        cf_stop = cross_fit(ps, stop_keep, prefer_continue=True)
        attrib = Counter()
        rescued = Counter()
        for k, name in enumerate(cf_rec["picks"]):
            p = byname[name]
            y = p.ys[k] if len(p.ys) > 1 else p.ys[0]
            if not is_continue(p):
                attrib[p.action] += (y - ac.ys[k]) / len(cf_rec["picks"])
                rescued[p.action] += int(y == 1 and ac.ys[k] == 0)
        best_rec = max((p for p in ps if p.action in RECOVERY), key=lambda p: (p.value, -p.cost))
        dead = all_fail([ep])
        out[ep.task_id] = {
            "ac": ac.value, "oracle_in_sample": in_sample(ps).value, "oracle_cross_fit": cf_all["value"],
            "rec_in_sample": in_sample(ps, rec_keep).value, "rec_cross_fit": cf_rec["value"],
            "stop_cross_fit": cf_stop["value"], "rec_picks": cf_rec["picks"],
            "rec_gain_by_action": dict(attrib), "rescued_folds_by_action": dict(rescued),
            "best_recovery_plan": best_rec.name, "best_recovery_value": best_rec.value,
            "all_fail_points": dead["decision_points_all_fail"], "points": dead["decision_points"],
            "all_fail_task": bool(dead["tasks_all_fail"])}
    return out


def regime(T: dict, name: str) -> dict:
    tasks = sorted(T)
    F = {t: 1 - T[t]["ac"] for t in tasks}
    G = {t: T[t]["rec_cross_fit"] - T[t]["ac"] for t in tasks}
    Gi = {t: T[t]["rec_in_sample"] - T[t]["ac"] for t in tasks}
    Gs = {t: T[t]["stop_cross_fit"] - T[t]["ac"] for t in tasks}
    stuck = [t for t in tasks if T[t]["ac"] < 1]
    by_action = Counter()
    rescued = Counter()
    for t in tasks:
        by_action.update(T[t]["rec_gain_by_action"])
        rescued.update(T[t]["rescued_folds_by_action"])
    fm = mean(F.values())
    return {"dataset": name, "tasks": len(tasks), "failure_mass": fm,
            "stuck_tasks": len(stuck), "never_solved_tasks": sum(T[t]["ac"] == 0 for t in tasks),
            "all_fail_tasks": sum(T[t]["all_fail_task"] for t in tasks),
            "rec_gain_cross_fit": mean(G.values()), "rec_gain_cross_fit_ci": task_boot(G),
            "rec_gain_in_sample": mean(Gi.values()), "stop_gain_cross_fit": mean(Gs.values()),
            "rescue_rate": (sum(G.values()) / sum(F.values())) if sum(F.values()) else None,
            "rescue_rate_ci": ratio_boot([(t, G[t], F[t]) for t in tasks]) if sum(F.values()) else None,
            "rescue_rate_in_sample": (sum(Gi.values()) / sum(F.values())) if sum(F.values()) else None,
            "stuck_with_positive_gain": sum(G[t] > 1e-12 for t in stuck),
            "stuck_with_any_recovery_success": sum(T[t]["best_recovery_value"] > 0 for t in stuck),
            "gain_on_unstuck_tasks": sum(G[t] for t in tasks if t not in stuck),
            "gain_by_action": {a: by_action[a] / len(tasks) for a in RECOVERY},
            "rescued_folds_by_action": {a: rescued[a] for a in RECOVERY},
            "per_task": {t: {"ac": T[t]["ac"], "rec_gain_cross_fit": G[t], "rec_gain_in_sample": Gi[t],
                             "best_recovery_plan": T[t]["best_recovery_plan"],
                             "best_recovery_value": T[t]["best_recovery_value"], "rec_picks": T[t]["rec_picks"]}
                         for t in stuck}}


def pooled_regime(TT: dict) -> dict:
    items, F, G = [], [], []
    by_action, rescued = Counter(), Counter()
    n = 0
    for name, T in TT.items():
        for t, r in T.items():
            f, g = 1 - r["ac"], r["rec_cross_fit"] - r["ac"]
            items.append((t, g, f))
            F.append(f)
            G.append(g)
            by_action.update(r["rec_gain_by_action"])
            rescued.update(r["rescued_folds_by_action"])
            n += 1
    stuck = [(name, t) for name, T in TT.items() for t, r in T.items() if r["ac"] < 1]
    pos = [(name, t) for name, t in stuck if TT[name][t]["rec_cross_fit"] - TT[name][t]["ac"] > 1e-12]
    neg = [(name, t) for name, t in stuck if TT[name][t]["rec_cross_fit"] - TT[name][t]["ac"] < -1e-12]
    return {"task_datasets": n, "clusters": len({t for t, _, _ in items}), "stuck": len(stuck),
            "rescue_rate": sum(G) / sum(F), "rescue_rate_ci": ratio_boot(items),
            "stuck_with_positive_gain": len(pos), "stuck_with_negative_gain": len(neg),
            "positive": [f"{a}:{b}" for a, b in pos], "negative": [f"{a}:{b}" for a, b in neg],
            "gain_sum_by_action": dict(by_action), "rescued_folds_by_action": dict(rescued)}


def env_experiment(data: dict, TT: dict) -> dict:
    a, b = PAIR
    A, B = TT[a], TT[b]
    if set(A) != set(B):
        raise ValueError(f"{a} and {b} do not have the same tasks")
    tasks = sorted(A)
    labels = {}
    for n in PAIR:
        labels[n] = {ep.task_id: episode_category(failure_labels(ep)) for ep in data[n]["episodes"]}

    def diff(f):
        d = {t: f(t) for t in tasks}
        pos, neg = sum(v > 1e-9 for v in d.values()), sum(v < -1e-9 for v in d.values())
        return {"mean": mean(d.values()), "ci": task_boot(d), "up": pos, "down": neg, "same": len(d) - pos - neg,
                "sign_p": sign_test(pos, neg)}

    out = {"tasks": len(tasks),
           "means": {k: {n: mean(TT[n][t][k] for t in tasks) for n in PAIR}
                     for k in ("ac", "oracle_in_sample", "oracle_cross_fit")},
           "ac": diff(lambda t: B[t]["ac"] - A[t]["ac"]),
           "oracle_in_sample": diff(lambda t: B[t]["oracle_in_sample"] - A[t]["oracle_in_sample"]),
           "oracle_cross_fit": diff(lambda t: B[t]["oracle_cross_fit"] - A[t]["oracle_cross_fit"]),
           "ac32_minus_oracle_in_sample4": diff(lambda t: B[t]["ac"] - A[t]["oracle_in_sample"]),
           "ac32_minus_oracle_cross_fit4": diff(lambda t: B[t]["ac"] - A[t]["oracle_cross_fit"]),
           "headroom_in_sample": {n: diff(lambda t, n=n: TT[n][t]["oracle_in_sample"] - TT[n][t]["ac"]) for n in PAIR},
           "headroom_cross_fit": {n: diff(lambda t, n=n: TT[n][t]["oracle_cross_fit"] - TT[n][t]["ac"]) for n in PAIR},
           "headroom_in_sample_change": diff(lambda t: (B[t]["oracle_in_sample"] - B[t]["ac"])
                                             - (A[t]["oracle_in_sample"] - A[t]["ac"])),
           "all_fail": {n: {"points": sum(TT[n][t]["points"] for t in tasks),
                            "points_all_fail": sum(TT[n][t]["all_fail_points"] for t in tasks),
                            "tasks_all_fail": sum(TT[n][t]["all_fail_task"] for t in tasks)} for n in PAIR},
           "all_fail_tasks_change": {"only_4k": sum(A[t]["all_fail_task"] and not B[t]["all_fail_task"] for t in tasks),
                                     "only_32k": sum(B[t]["all_fail_task"] and not A[t]["all_fail_task"] for t in tasks)},
           "per_task": {t: {"label_4k": labels[a][t], "label_32k": labels[b][t],
                            **{f"{k}_{n}": TT[n][t][k] for n in PAIR
                               for k in ("ac", "oracle_in_sample", "oracle_cross_fit", "all_fail_points", "points")}}
                        for t in tasks}}
    ch = out["all_fail_tasks_change"]
    out["all_fail_tasks_change"]["mcnemar_p"] = sign_test(ch["only_4k"], ch["only_32k"])
    for n in PAIR:
        af = out["all_fail"][n]
        af["share_points"] = af["points_all_fail"] / af["points"]
    # where did the 4k failures go: always-continue change by the 4k failure label (headroom.failure_labels)
    by_label = defaultdict(list)
    for t in tasks:
        by_label[labels[a][t] or "no_failure"].append(t)
    out["ac_by_4k_label"] = {k: {"tasks": len(v), "ac_4k": mean(A[t]["ac"] for t in v),
                                 "ac_32k": mean(B[t]["ac"] for t in v), "env": k in ENV} for k, v in sorted(by_label.items())}
    m = json.loads((REPO / "results/headroom/results.json").read_text())["headroom"]
    out["confounds"] = confounds(data)
    out["_headroom_check"] = {n: (m[n]["means"]["oracle_cross_fit"], mean(TT[n][t]["oracle_cross_fit"] for t in tasks))
                              for n in PAIR}
    return out


def confounds(data: dict) -> dict:
    """What else differs between the two batches, read from the run manifests."""
    out = {}
    for n in PAIR:
        vals = defaultdict(set)
        for ep in data[n]["episodes"]:
            m = json.loads((ep.run_dir / "manifest.json").read_text())
            vals["max_output_tokens"].add(m["config"]["worker"]["max_output_tokens"])
            vals["cpus"].add(m["config"]["swepro"]["cpus"])
            vals["code_commit"].add((m.get("code") or {}).get("commit", "")[:7])
            vals["model"].add(m["config"]["worker"].get("model", ""))
            vals["temperature"].add(m["config"]["worker"].get("temperature"))
        out[n] = {k: sorted(v, key=str) for k, v in vals.items()}
    return out


# --- checks ------------------------------------------------------------------------------------------

def checks(data: dict) -> dict:
    """Reproduce the published numbers; raise if anything differs."""
    out, bad = {}, []
    for n, ds in data.items():
        rep = ds["report"]["sweep"]["0.0"]
        eps = ds["episodes"]
        acr = evaluate([AlwaysContinue()], eps)["always-continue"]
        orc = oracle(eps, 0.0, ds["actions"])["summary"]["success_fixed"]
        ac_pts = defaultdict(list)
        for p in ds["points"]:
            if p.first:
                ac_pts[p.task].append(p.v("continue_to_end"))
        mine = mean(mean(v) for v in ac_pts.values())
        r = {"always_continue": acr["summary"]["success_fixed"], "from_points": mine,
             "report_always_continue": rep["baselines"]["always-continue"]["success_fixed"],
             "oracle": orc, "report_oracle": rep["oracle"]["success_fixed"]}
        r["match"] = (abs(r["always_continue"] - r["report_always_continue"]) < 1e-9
                      and abs(r["from_points"] - r["always_continue"]) < 1e-9
                      and abs(r["oracle"] - r["report_oracle"]) < 1e-9)
        # per-state means: the progress report's success_by_state covers its training points
        if not ds["report"]["test"]:
            sbs, nbs = ds["report"]["success_by_state"], ds["report"]["n_by_state"]
            for s in STATES:
                for a in ds["actions"]:
                    sel = [p for p in ds["points"] if p.state == s and a in p.ys]
                    want_n, want_v = nbs[s][a], sbs[s][a]
                    got_v = round(mean(p.v(a) for p in sel), 3) if sel else None
                    if len(sel) != want_n or got_v != want_v:
                        bad.append(f"{n} success_by_state[{s}][{a}]: {got_v} (n {len(sel)}) vs report {want_v} (n {want_n})")
            r["success_by_state_match"] = not any(b.startswith(f"{n} success_by_state") for b in bad)
        if not r["match"]:
            bad.append(f"{n}: always-continue / oracle {r} differ from results/progress/{n}/results.json")
        out[n] = r
    if bad:
        raise SystemExit("structure: reproduction failed:\n  " + "\n  ".join(bad))
    return out


# --- run -----------------------------------------------------------------------------------------------

def run(names=tuple(DATASETS)) -> dict:
    data = load_all(names)
    res = {"datasets": list(names), "step_cap": STEP_CAP, "branch_steps": BRANCH_STEPS,
           "reproduced": checks(data)}
    allpts = [p for n in names for p in data[n]["points"]]
    res["points"] = {n: {"points": len(data[n]["points"]), "tasks": len({p.task for p in data[n]["points"]}),
                         "states": dict(Counter(p.state for p in data[n]["points"])),
                         "equal_horizon": sum(p.equal_horizon for p in data[n]["points"]),
                         "last_point_kinds": dict(Counter(p.kind for p in data[n]["points"] if p.last)),
                         "episodes_reaching_cp20": sum(p.last_step == 20 for p in data[n]["points"] if p.first)}
                     for n in names}
    pres = {n: preservation(data[n]["points"]) for n in names}
    if len(names) > 1:
        pres[POOLED] = preservation(allpts)
    res["preservation"] = pres
    res["violations"] = violations(pres)
    res["harm"] = {n: harm(data[n]["points"]) for n in names}
    if len(names) > 1:
        res["harm"][POOLED] = harm(allpts)
    TT = {n: task_rows(data[n]) for n in names}
    res["regime"] = {n: regime(TT[n], n) for n in names}
    if len(names) > 1:
        res["regime_pooled"] = pooled_regime(TT)
        F = [res["regime"][n]["failure_mass"] for n in names]
        G = [res["regime"][n]["rec_gain_cross_fit"] for n in names]
        res["regime_correlation"] = spearman(F, G)
        hi = res["regime_pooled"]["rescue_rate_ci"][1]
        for n in names:
            r = res["regime"][n]
            r["bound_pooled_rate"] = r["failure_mass"] * res["regime_pooled"]["rescue_rate"]
            r["bound_pooled_upper"] = r["failure_mass"] * hi
    if all(n in names for n in PAIR):
        res["environment"] = env_experiment(data, TT)
        for n, (want, got) in res["environment"].pop("_headroom_check").items():
            if abs(want - got) > 1e-9:
                raise SystemExit(f"structure: cross-fit oracle {got} for {n} differs from results/headroom ({want})")
    if FIG_SET in names:
        res["none_check"] = [{"task": p.task, "label": p.label, "step": p.step, "last": p.last,
                              "continue_10": p.v("continue"), "continue_to_end": p.v("continue_to_end"),
                              "restart_full": p.v("restart_full"), "budget_continue_to_end": p.budget["continue_to_end"],
                              "budget_restart_full": p.budget["restart_full"]}
                             for p in data[FIG_SET]["points"] if p.state == "none"]
        res["figure"] = figure_data(pres[FIG_SET])
    res["caveats"] = caveats(res)
    return res


def figure_data(pr: dict) -> dict:
    """State x action at equal budget for docs/final_report/make_figures.py."""
    out = {}
    for s in STATES:
        if s not in pr:
            continue
        g = pr[s]
        cells = {a: {"mean": g["means"][a]["mean"], "n": g["means"][a]["n"]} for a in TEN + ("stop",)}
        eq = g["rest_equal"]
        cells["continue_to_end_eq"] = {"mean": eq["mean_a"] if eq else None, "n": eq["n"] if eq else 0}
        cells["restart_full_eq"] = {"mean": eq["mean_b"] if eq else None, "n": eq["n"] if eq else 0}
        lg = g["rest_longer_restart"]
        cells["continue_to_end_lt"] = {"mean": lg["mean_a"] if lg else None, "n": lg["n"] if lg else 0}
        cells["restart_full_lt"] = {"mean": lg["mean_b"] if lg else None, "n": lg["n"] if lg else 0,
                                    "extra_steps": lg["extra_steps_b"] if lg else None}
        out[s] = cells
    return out


def caveats(res: dict) -> list:
    out = ["Progress states are read from the held-out tests at the decision point (the `stop` outcome), so they "
           "describe the point; a controller could not observe them.",
           "Points on the same base run share its last-point continue repeats, so `continue_to_end` values of a "
           "task's first and last point are not independent. Intervals resample tasks, which keeps such points together.",
           "At non-final points, continue's 10-step value mixes one base-segment repeat with two branch repeats; "
           "all three were given 10 steps from the same state.",
           "rollback exists only at non-first points (at the first point it is restart), so rollback cells rest on "
           "fewer points, mostly cp20 and early submits of runs that reached step 10.",
           "Small cells: every state x dataset cell with n < 10 is a hint, not evidence."]
    for n, r in res["points"].items():
        out.append(f"{n}: {r['equal_horizon']} of {r['points']} decision points have equal horizons for "
                   f"continue_to_end and restart_full ({r['episodes_reaching_cp20']} of {r['tasks']} base runs reach step 20).")
    return out


# --- report ------------------------------------------------------------------------------------------

def f3(x) -> str:
    return "-" if x is None else f"{x:.3f}"


def f2(x) -> str:
    return "-" if x is None else f"{x:.2f}"


def ci(c) -> str:
    return "-" if c is None else f"[{c[0]:+.3f}, {c[1]:+.3f}]"


def cmp_cell(c) -> str:
    if not c:
        return "-"
    return f"{c['diff']:+.3f} {ci(c['ci'])} (n {c['n']}, {c['a_better']}/{c['tie']}/{c['b_better']})"


def write(res: dict, out: Path, cmd: str = "python -m policies.structure") -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=1, default=str))
    names = res["datasets"]
    P = res["preservation"]
    L = ["# Action structure at equal step budget", "",
         f"AI-generated (Claude). No model calls. Command: `{cmd}` (with `~/.cache/cs238/venvs/harness/bin/python`, "
         "from the repo root). Every number below is printed by `policies/structure.py`; `results.json` holds the "
         "same numbers. Success = held-out tests pass (fixed checker).", "",
         "## 0. Reproduction and step budgets", "",
         "The script stops with an error unless always-continue and the in-sample oracle reproduce "
         "`results/progress/<dataset>/results.json` (lambda 0), its per-state means reproduce the dev reports' "
         "`success_by_state`, and its cross-fit oracle reproduces `results/headroom/results.json`.", "",
         "| Dataset | Points | Tasks | always-continue (here / report) | oracle (here / report) | states done/partial/none/broken | "
         "base runs reaching step 20 | equal-horizon points |", "|---|---:|---:|---:|---:|---|---:|---:|"]
    for n in names:
        r, pt = res["reproduced"][n], res["points"][n]
        st = "/".join(str(pt["states"].get(s, 0)) for s in STATES)
        L.append(f"| {n} | {pt['points']} | {pt['tasks']} | {f3(r['always_continue'])} / {f3(r['report_always_continue'])} | "
                 f"{f3(r['oracle'])} / {f3(r['report_oracle'])} | {st} | {pt['episodes_reaching_cp20']} | {pt['equal_horizon']} |")
    L += ["", "Steps each arm may take after a decision point at step s (cap 30, 10-step branches):", "",
          "| Arm | Keeps | Steps after the point |", "|---|---|---|",
          "| continue (10-step) | files + history | 10 |", "| reset_context | files | 10 |",
          "| rollback (not at the first point, where it is restart) | previous checkpoint's files + history | 10 |",
          "| restart | nothing | 10 |", "| restart_full | nothing | 30 - s (restart's samples when 30 - s <= 10) |",
          "| continue_to_end (= always-continue from here) | files + history | (step of the last decision point - s) + 10 |",
          "| stop | files | 0 |", "",
          "continue_to_end and restart_full get the same horizon only when the base run reached step 20 (then both end "
          "at step 30). When the base run ended with an early submit at step t < 20, always-continue rejects the submit and "
          "gets one 10-step continue branch, so it ends at t + 10 while restart_full ends at 30: restart_full gets "
          "20 - t more steps. Those points are reported separately as 'restart_full longer'. The scratchpad analysis "
          "called always-continue 'the same remaining budget' at every point; that holds only at the equal-horizon points.", ""]

    L += ["## 1. Work preservation", "",
          "Claim tested: at equal budget, success falls with how much state an action discards. Order by state kept: "
          "continue (files + history) > reset_context (files) > rollback (previous checkpoint's files + history) > "
          "restart (nothing); and continue_to_end (files + history) > restart_full (nothing) over the rest of the run. "
          "Point-level means (each decision point counts once), 95% interval resampling tasks. A comparison cell reads "
          "`diff [95%] (n points, a better / tie / b better)`, diff = success(a) - success(b) at the same decision "
          "points; positive supports the claim.", ""]
    if POOLED in P:
        pp = P[POOLED]
        L += ["### Summary (pooled over the five datasets)", "",
              "| Comparison | Budget | done | not done (partial + none + broken) |", "|---|---|---|---|"]
        for a, b in LADDER:
            k = f"{a}-{b}"
            L.append(f"| {a} - {b} | 10 steps each | {cmp_cell(pp['done']['ladder'][k])} | {cmp_cell(pp['not_done']['ladder'][k])} |")
        for key, lab in (("rest_equal", "to step 30 for both (equal horizon)"),
                         ("rest_equal_nonfinal", "to step 30, non-final points only (20 steps each)"),
                         ("rest_longer_restart", "restart_full has more steps (unequal)")):
            L.append(f"| continue_to_end - restart_full | {lab} | {cmp_cell(pp['done'][key])} | {cmp_cell(pp['not_done'][key])} |")
        L.append(f"| restart_full - restart (budget effect, same start) | more than 10 vs. 10 steps | "
                 f"{cmp_cell(pp['done']['budget_effect'])} | {cmp_cell(pp['not_done']['budget_effect'])} |")
        mo = {g: pp[g]["monotone"] for g in ("done", "partial", "none", "broken", "not_done") if g in pp}
        L += ["", "Points where the 10-step order continue >= reset_context >= rollback >= restart holds (ties count as holding; "
              "'flat' = every 10-step arm has the same success, so the order holds trivially): "
              + "; ".join(f"{g} {m['monotone']}/{m['points']} ({f2(m['share'])}), {m['flat']} flat, "
                          f"{m['monotone_informative']}/{m['informative']} of the rest" for g, m in mo.items()) + ".", ""]
    for n in names + ([POOLED] if POOLED in P else []):
        L += [f"### {n}", "",
              "| State | Points | continue | reset_context | rollback | restart | stop | continue_to_end | restart_full | "
              "order holds / flat |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
        for g, r in P[n].items():
            m = r["means"]
            L.append(f"| {g} | {r['points']} | " + " | ".join(f"{f2(m[a]['mean'])} ({m[a]['n']})"
                                                           for a in TEN + ("stop", "continue_to_end", "restart_full"))
                     + f" | {r['monotone']['monotone']}/{r['monotone']['points']}, {r['monotone']['flat']} flat |")
        L += ["", "(continue_to_end and restart_full means here mix budgets; use the paired comparisons below.)", "",
              "10-step branches (equal budget):", "",
              "| State | " + " | ".join(f"{a} - {b}" for a, b in LADDER) + " |", "|---|" + "---|" * len(LADDER)]
        for g, r in P[n].items():
            L.append(f"| {g} | " + " | ".join(cmp_cell(r["ladder"][f"{a}-{b}"]) for a, b in LADDER) + " |")
        L += ["", "Rest of the run, continue_to_end - restart_full. 'Equal horizon': both may run to step 30 (the base run "
              "reached step 20; at cp20 both get 10 steps and restart_full is restart). 'Non-final': the equal-horizon points "
              "before the last decision point (20 steps each). 'restart_full longer': restart_full had more steps (mean extra "
              "steps in the next column). Last column: the budget effect at a fixed start, restart_full - restart (both from "
              "the original files; restart_full with more than 10 steps).", "",
              "| State | equal horizon | of which non-final | restart_full longer | extra steps | restart_full - restart |",
              "|---|---|---|---|---:|---|"]
        for g, r in P[n].items():
            lg = r["rest_longer_restart"]
            L.append(f"| {g} | {cmp_cell(r['rest_equal'])} | {cmp_cell(r['rest_equal_nonfinal'])} | {cmp_cell(lg)} | "
                     f"{'-' if not lg else format(lg['extra_steps_b']['mean'], '.1f')} | {cmp_cell(r['budget_effect'])} |")
        L.append("")
    V = res["violations"]
    L += ["### Where the ordering fails", "",
          "Every dataset x state cell (states done/partial/none/broken/not_done; pooled included) where the action that "
          f"keeps less state has the higher mean. 'Excludes 0' = the 95% interval is entirely below 0 and rests on at least "
          f"{MIN_TASKS} tasks (with fewer, the task bootstrap is degenerate).", "",
          "| Dataset | State | Comparison (a - b) | Budget | n | Tasks | diff [95%] | Excludes 0 |", "|---|---|---|---|---:|---:|---|---|"]
    for v in V:
        L.append(f"| {v['dataset']} | {v['state']} | {v['comparison']} | {v['kind']} | {v['n']} | {v['tasks']} | "
                 f"{v['diff']:+.3f} {ci(v['ci'])} | {'yes' if v['excludes_zero'] else ('n/a, < ' + str(MIN_TASKS) + ' tasks' if v['degenerate'] else 'no')} |")
    sig = [v for v in V if v["excludes_zero"]]
    L += ["", f"{len(V)} cells violate the ordering, {sum(v['kind'] == '10-step' for v in V)} of them at 10 steps and "
          f"{sum(v['kind'] == 'rest of run, equal horizon' for v in V)} at equal horizon; {len(sig)} have an interval "
          "excluding 0 on at least " + str(MIN_TASKS) + " tasks"
          + (": " + "; ".join(f"{v['dataset']} {v['state']} {v['comparison']} ({v['kind']})" for v in sig) if sig else "") + ".", ""]
    if "none_check" in res:
        nc = res["none_check"]
        L += [f"### The 'none' state on {FIG_SET} (the old heatmap's exception)", "",
              "The old figure compared the 10-step continue branch with restart_full, which had 20 steps at these points.", "",
              "| Task | Point | 10-step continue | continue_to_end (steps) | restart_full (steps) |", "|---|---|---:|---:|---:|"]
        for r in nc:
            L.append(f"| {r['task']} | {r['label']} | {f2(r['continue_10'])} | {f2(r['continue_to_end'])} ({r['budget_continue_to_end']}) | "
                     f"{f2(r['restart_full'])} ({r['budget_restart_full']}) |")
        eq = [r for r in nc if r["budget_continue_to_end"] == r["budget_restart_full"]]
        L += ["", f"Means over {len(nc)} points: 10-step continue {f3(mean(r['continue_10'] for r in nc))}, continue_to_end "
              f"{f3(mean(r['continue_to_end'] for r in nc))}, restart_full {f3(mean(r['restart_full'] for r in nc))}. "
              f"Equal-horizon points: {len(eq)}"
              + (f" (continue_to_end {f3(mean(r['continue_to_end'] for r in eq))}, restart_full {f3(mean(r['restart_full'] for r in eq))})"
                 if eq else "") + ".", ""]

    L += ["## 2. Harm from a solved state", "",
          "Decision points whose current files already pass the held-out tests ('done'). For each arm: branch outcomes "
          "that end unsolved. For restart and restart_full this is a failure to re-solve from the original files, not "
          "damage to the solution. Upper bounds are exact (Clopper-Pearson) one-sided 95%. Samples from the same point "
          "share a start, so the per-point bound (any of its repeats unsolved) is the conservative one. continue_to_end "
          "(always-continue from the point to the end of the run) is counted once per base run, from its first done "
          "point, because a run's done points share the same last-point repeats; its 'points' are base runs.", "",
          "| Dataset | Arm | Steps | Unsolved / samples | rate | 95% upper | Points with any unsolved / points | 95% upper | Tasks affected |",
          "|---|---|---|---:|---:|---:|---:|---:|---:|"]
    for n, h in res["harm"].items():
        for a in HARM_ARMS:
            x = h[a]
            if not x["samples"]:
                continue
            L.append(f"| {n} | {a} | {','.join(map(str, x['budget'])) if len(x['budget']) < 4 else str(min(x['budget'])) + '-' + str(max(x['budget']))} | "
                     f"{x['unsolved']} / {x['samples']} | {f3(x['rate'])} | {f3(x['upper95'])} | "
                     f"{x['points_any_unsolved']} / {x['points']} | {f3(x['points_upper95'])} | {x['tasks_any_unsolved']} / {x['tasks']} |")
    L.append("")

    if "environment" in res:
        E = res["environment"]
        a, b = PAIR
        L += ["## 3. Environment natural experiment: SWE-bench Pro 4k vs. 32k", "",
              f"The same {E['tasks']} tasks, collected twice. Per task: always-continue (AC), in-sample oracle (Ois) and "
              "cross-fit oracle (Ocf, as in results/headroom). Differences are 32k - 4k, paired over tasks; 'up/same/down' "
              "count tasks; p is the exact two-sided sign test.", "",
              "| Quantity | 4k | 32k | 32k - 4k [95%] | tasks up / same / down | sign p |", "|---|---:|---:|---|---|---:|"]
        for k, lab in (("ac", "always-continue"), ("oracle_in_sample", "in-sample oracle"), ("oracle_cross_fit", "cross-fit oracle")):
            d = E[k]
            L.append(f"| {lab} | {f3(E['means'][k][a])} | {f3(E['means'][k][b])} | {d['mean']:+.3f} {ci(d['ci'])} | "
                     f"{d['up']} / {d['same']} / {d['down']} | {d['sign_p']:.4f} |")
        for k, lab in (("headroom_in_sample", "headroom Ois - AC"), ("headroom_cross_fit", "headroom Ocf - AC")):
            L.append(f"| {lab} | {E[k][a]['mean']:+.3f} {ci(E[k][a]['ci'])} | {E[k][b]['mean']:+.3f} {ci(E[k][b]['ci'])} | - | - | - |")
        d = E["headroom_in_sample_change"]
        L.append(f"| change in Ois - AC | - | - | {d['mean']:+.3f} {ci(d['ci'])} | {d['up']} / {d['same']} / {d['down']} | {d['sign_p']:.4f} |")
        for k, lab in (("ac32_minus_oracle_in_sample4", "AC 32k - in-sample oracle 4k"),
                       ("ac32_minus_oracle_cross_fit4", "AC 32k - cross-fit oracle 4k")):
            d = E[k]
            L.append(f"| {lab} | - | - | {d['mean']:+.3f} {ci(d['ci'])} | {d['up']} / {d['same']} / {d['down']} | {d['sign_p']:.4f} |")
        af = E["all_fail"]
        L.append(f"| all-fail decision points | {af[a]['points_all_fail']}/{af[a]['points']} ({f3(af[a]['share_points'])}) | "
                 f"{af[b]['points_all_fail']}/{af[b]['points']} ({f3(af[b]['share_points'])}) | - | - | - |")
        ch = E["all_fail_tasks_change"]
        L.append(f"| all-fail tasks | {af[a]['tasks_all_fail']} | {af[b]['tasks_all_fail']} | - | "
                 f"all-fail only at 4k {ch['only_4k']}, only at 32k {ch['only_32k']} | {ch['mcnemar_p']:.4f} |")
        L += ["", "Always-continue by the 4k failure label (`policies.headroom.failure_labels`; environment = truncation or timeout):", "",
              "| 4k label | Tasks | AC 4k | AC 32k |", "|---|---:|---:|---:|"]
        for k, r in E["ac_by_4k_label"].items():
            L.append(f"| {k}{' (environment)' if r['env'] else ''} | {r['tasks']} | {f3(r['ac_4k'])} | {f3(r['ac_32k'])} |")
        L += ["", "Per task:", "",
              "| Task | 4k label | AC 4k | AC 32k | Ois 4k | Ois 32k | Ocf 4k | Ocf 32k | all-fail points 4k | 32k | 32k label |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
        for t, r in E["per_task"].items():
            L.append(f"| {t} | {r['label_4k'] or '-'} | {f2(r['ac_' + a])} | {f2(r['ac_' + b])} | {f2(r['oracle_in_sample_' + a])} | "
                     f"{f2(r['oracle_in_sample_' + b])} | {f2(r['oracle_cross_fit_' + a])} | {f2(r['oracle_cross_fit_' + b])} | "
                     f"{r['all_fail_points_' + a]}/{r['points_' + a]} | {r['all_fail_points_' + b]}/{r['points_' + b]} | {r['label_32k'] or '-'} |")
        c = E["confounds"]
        L += ["", "What else changed between the batches (from the run manifests):", ""]
        for k in c[a]:
            L.append(f"- {k}: {a} {', '.join(map(str, c[a][k]))}; {b} {', '.join(map(str, c[b][k]))}")
        L += ["- Each batch has its own base runs (temperature 1), so the decision points and their states differ; the "
              "comparison is per task, not per decision point.",
              "- The output cap and the CPU count changed together, so their effects cannot be separated. "
              "`harness/config/pilot.toml` records that cold builds took 185-202 s at 2 CPUs, over the 120 s command limit.", ""]

    R = res["regime"]
    L += ["## 4. Regime: P(stuck) x rescue rate", "",
          "Per task: failure mass F = 1 - AC (P(stuck) under always-continue). Recovery gain G = cross-fit value of the best "
          "plan among {always-continue} and {a recovery action (reset_context, rollback, restart, restart_full) at any "
          "decision point}, minus AC; choose on 2 repeats, score on the third, ties to always-continue. Stop is excluded "
          "(its gain is shown separately). Rescue rate r = sum G / sum F (95% interval: tasks resampled, ratio of sums).", "",
          "By construction: (i) G = 0 on every task with AC = 1 (no plan beats 3/3 on the two selection repeats, and ties "
          "go to continue), so all gain comes from stuck tasks and G <= F; (ii) dataset G = F x r is an identity, so F and G "
          "share a term and their correlation across datasets is partly forced. The informative quantity is r.", "",
          "| Dataset | Tasks | F = 1 - AC | stuck tasks (AC < 1) | AC = 0 | all-fail tasks | G cross-fit [95%] | G in-sample | "
          "stop gain cross-fit | r [95%] | r in-sample | F x pooled r (upper) |", "|---|---:|---:|---:|---:|---:|---|---:|---:|---|---:|---|"]
    for n in names:
        r = R[n]
        bnd = f"{f3(r.get('bound_pooled_rate'))} ({f3(r.get('bound_pooled_upper'))})" if "bound_pooled_rate" in r else "-"
        L.append(f"| {n} | {r['tasks']} | {f3(r['failure_mass'])} | {r['stuck_tasks']} | {r['never_solved_tasks']} | "
                 f"{r['all_fail_tasks']} | {r['rec_gain_cross_fit']:+.3f} {ci(r['rec_gain_cross_fit_ci'])} | "
                 f"{r['rec_gain_in_sample']:+.3f} | {r['stop_gain_cross_fit']:+.3f} | {f3(r['rescue_rate'])} {ci(r['rescue_rate_ci'])} | "
                 f"{f3(r['rescue_rate_in_sample'])} | {bnd} |")
    if "regime_pooled" in res:
        pr, sc = res["regime_pooled"], res["regime_correlation"]
        L += ["", f"Pooled over the {pr['task_datasets']} task-datasets ({pr['clusters']} distinct tasks; the 24 SWE-bench Pro dev "
              f"tasks appear in both batches and are resampled together): rescue rate {f3(pr['rescue_rate'])} "
              f"{ci(pr['rescue_rate_ci'])}. Of {pr['stuck']} stuck task-datasets, {pr['stuck_with_positive_gain']} have a "
              f"positive cross-fit recovery gain and {pr['stuck_with_negative_gain']} a negative one.",
              "",
              "Positive: " + (", ".join(pr["positive"]) or "-") + ". Negative: " + (", ".join(pr["negative"]) or "-") + ".", "",
              "Which actions carry the cross-fit gain (sum over task-datasets of each fold's (picked plan - AC on the held-out "
              "repeat) / 3, by the picked action; 'rescued folds' = folds where the pick succeeded and AC failed):", "",
              "| Action | Gain sum | Rescued folds |", "|---|---:|---:|"]
        for a in RECOVERY:
            L.append(f"| {a} | {pr['gain_sum_by_action'].get(a, 0.0):+.3f} | {pr['rescued_folds_by_action'].get(a, 0)} |")
        L += ["", f"Across the {sc['n']} datasets, Spearman rho(F, G) = {sc['rho']:.2f}, exact one-sided permutation "
              f"p = {sc['p_one_sided']:.3f} ({sc['permutations']} permutations). This is partly forced by (i) and (ii) above "
              "and rests on 5 points; do not read it as evidence that recovery works better where agents fail more.", ""]
        L += ["Stuck tasks per dataset (AC < 1): best recovery plan in-sample and cross-fit gain.", "",
              "| Dataset | Task | AC | best recovery plan (in-sample) | its value | G cross-fit | cross-fit picks |", "|---|---|---:|---|---:|---:|---|"]
        for n in names:
            for t, r in sorted(R[n]["per_task"].items()):
                L.append(f"| {n} | {t} | {f2(r['ac'])} | {r['best_recovery_plan']} | {f2(r['best_recovery_value'])} | "
                         f"{r['rec_gain_cross_fit']:+.3f} | {', '.join(r['rec_picks'])} |")
        L.append("")
    L += ["## Caveats printed by the script", ""] + [f"- {c}" for c in res["caveats"]]
    (out / "REPORT.md").write_text("\n".join(L) + "\n")


def summary(res: dict) -> list:
    """A few headline lines for stdout."""
    P = res["preservation"].get(POOLED) or res["preservation"][res["datasets"][0]]
    out = []
    nd = P.get("not_done")
    if nd:
        out.append("pooled not-done, 10-step: " + "; ".join(f"{k} {cmp_cell(v)}" for k, v in nd["ladder"].items()))
        out.append(f"pooled not-done, rest of run equal horizon: {cmp_cell(nd['rest_equal'])}; restart_full longer: "
                   f"{cmp_cell(nd['rest_longer_restart'])}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    res = run()
    cmd = "python -m policies.structure" + (f" --out {args.out}" if args.out != OUT else "")
    write(res, args.out, cmd)
    for line in summary(res):
        print(line)
    print(f"wrote {args.out}/REPORT.md")


if __name__ == "__main__":
    main()
