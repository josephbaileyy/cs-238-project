"""Belief-based recovery controller (issues #11, #12). AI-assisted (Claude); see policies/README.md.

    python -m policies.pomdp runs/stage2-issues/stage2-issues-* --supplements runs/stage2-restart-full \
        --json results/nov25/results.json

The POMDP is the one in the status update (docs/status_update):

- Hidden state h = (d, q): difficulty d in {easy, hard}, attempt status q in
  {S solved, C on track, R stuck in context, X bad code}. 8 values.
- Observation at a decision point o = (submitted, visible tests pass), 4 values, as in
  the status update. The held-out results are never part of o. Other feature sets are
  ablations (ABLATIONS), including "visible3", which separates visible tests that fail
  from visible tests where nothing passed (not collected or a broken command).
- Actions: continue, reset_context, rollback, restart, stop, and the extra arm
  restart_full when every episode has it. As in the evaluator, the controller makes
  at most one recovery choice: continue at a non-final decision point follows the base
  trajectory to the next one, and anything else ends the episode.
- Reward 1[held-out pass] - lambda * cost_usd, with lambda swept.

Fitting (team choice (a) in docs/POMDP_FORMULATION_DRAFT.md: define q by outcomes):

- q at a training decision point is S if stopping there passes the held-out tests;
  otherwise the status whose action does best: C (continue), R (reset_context) or X
  (rollback / restart / restart_full); ties go to the least intervention, and a point
  where nothing works is X.
- d is hard for a task if any of its decision points is not S.
- prior P(h) at the first decision point, O(o | h), T(h' | h, continue) between
  consecutive decision points (d never changes), P(success | h, a) and the mean branch
  cost of each action, all by counting. Sparse cells are shrunk toward the pooled
  estimate over d (strength `beta`), which is itself add-`alpha` smoothed.

Solving: the belief is updated by Bayes' rule, b'(h') ∝ O(o'|h') Σ_h T(h'|h) b(h).
After cp10 every next decision point is the last one (cp20, or a submission or exit,
which ends the base trajectory), so exact backward induction is two levels deep:
Q(b, continue) = Σ_o' P(o'|b) max_a Q_last(b'_o', a) - lambda * E[segment cost].
QMDP instead assumes the state is known after the next step:
Q(b, a) = Σ_h b(h) Q_MDP(h, a).

Evaluation is leave-one-task-out: fit on the other tasks, play the policy on the
held-out task with policies.evaluate.rollout, then average per task as evaluate() does.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean

from .baselines import EXTRA_ACTIONS, Observation, Policy, baselines
from .evaluate import METRICS, Episode, evaluate, frontier, has_action, has_visible_tests, rollout, supplements_for

STATUSES = ("S", "C", "R", "X")
DIFFICULTIES = ("easy", "hard")
HIDDEN = tuple((d, q) for d in DIFFICULTIES for q in STATUSES)
# Observation features (ablations in the report). "visible3" separates visible tests that
# fail from visible tests that never pass anything (not collected / broken command): on 3
# of the 24 dev tasks the visible tests never ran, and those tasks mostly pass held-out.
# "visible" has a third value, "no_tests", for tasks with no visible tests at all (Nov 29). Before, those
# read as a visible fail, and they are mostly solved, which pulled the visible signal the wrong way.
FEATURE_VALUES = {"submitted": (False, True), "visible": (False, True, "no_tests"),
                  "visible3": ("pass", "fail", "none")}
MAIN_FEATURES = ("submitted", "visible")   # as in the status update; visible3 is an ablation
# Which status each recovery action is the answer to (stop <-> S).
STATUS_OF = {"continue": "C", "reset_context": "R", "rollback": "X", "restart": "X", "restart_full": "X"}
# Tie order: least intervention first.
PREFERENCE = ("continue", "stop", "reset_context", "rollback", "restart", "restart_full")
BRANCH_STEPS = 10


@dataclass
class Point:
    """One decision point of a training episode, with what fitting needs."""
    task_id: str
    first: bool
    last: bool
    raw: tuple             # (submitted, visible pass, passing visible tests, task has visible tests)
    success: dict          # action -> mean held-out success over repeats
    cost: dict             # action -> mean branch cost (USD); stop costs 0
    segment_cost: float    # base trajectory cost to the next decision point (non-last only)


def feature(name: str, submitted: bool, visible_pass: bool, passed: int, visible_tests: bool = True):
    if name == "submitted":
        return bool(submitted)
    if name == "visible":
        return bool(visible_pass) if visible_tests else "no_tests"
    if name == "visible3":
        return "pass" if visible_pass else ("none" if passed == 0 else "fail")
    raise ValueError(name)


def obs_space(features: tuple) -> tuple:
    out = [()]
    for f in features:
        out = [o + (v,) for o in out for v in FEATURE_VALUES[f]]
    return tuple(out)


def is_last(obs: Observation) -> bool:
    """Known at decision time: a submission or exit ends the base trajectory, and after
    the last scheduled step there is no further one (step cap - step <= branch length)."""
    return obs.kind != "fixed" or obs.submitted or obs.steps_left <= obs.branch_steps   # BRANCH_STEPS except DeepSWE


def points(ep: Episode) -> list[Point]:
    out = []
    for i, cp in enumerate(ep.checkpoints):
        succ, cost = {}, {}
        for (label, a), reps in ep.outcomes.items():
            if label != cp["label"]:
                continue
            if a == "rollback" and i == 0:   # the same state as restart; not a separate action
                continue
            succ[a] = mean(o.success_fixed for o in reps)
            cost[a] = mean(o.cost_usd for o in reps)
        last = i + 1 == len(ep.checkpoints)
        seg = ep.outcomes[(cp["label"], "continue")][0].cost_usd if not last else 0.0
        vis = cp.get("visible") or {}
        raw = (bool(cp.get("submitted")), bool(vis.get("all_passed")), (vis.get("counts") or {}).get("passed", -1),
               has_visible_tests(vis))
        out.append(Point(ep.task_id, i == 0, last, raw, succ, cost, seg))
    return out


def label(p: Point) -> str:
    if p.success.get("stop", 0) >= 1:
        return "S"
    best_q, best = "X", 0.0
    for a in ("continue", "reset_context", "rollback", "restart", "restart_full"):
        if a in p.success and p.success[a] > best + 1e-9:
            best_q, best = STATUS_OF[a], p.success[a]
    return best_q


def _normalize(d: dict) -> dict:
    z = sum(d.values())
    return {k: v / z for k, v in d.items()} if z > 0 else {k: 1 / len(d) for k in d}


@dataclass
class Model:
    actions: tuple
    features: tuple
    prior: dict                       # h -> P(h) at the first decision point
    O: dict                           # h -> {o: P(o | h)}
    T: dict                           # h -> {h': P(h' | h, continue)}
    success: dict                     # h -> {a: P(held-out pass | h, a)}
    cost: dict                        # (a, first) -> mean branch cost (USD)
    segment_cost: float               # mean base cost from a first to a next decision point
    labels: list = field(default_factory=list)   # (task, first, obs, h) of the training points

    # --- belief ---
    def key(self, submitted: bool, visible_pass: bool, passed: int, visible_tests: bool = True) -> tuple:
        return tuple(feature(f, submitted, visible_pass, passed, visible_tests) for f in self.features)

    def update(self, b: dict, o: tuple) -> dict:
        return _normalize({h: b[h] * self.O[h][o] for h in HIDDEN})

    def predict(self, b: dict) -> dict:
        return {h2: sum(b[h] * self.T[h][h2] for h in HIDDEN) for h2 in HIDDEN}

    def p_obs(self, b: dict) -> dict:
        return {o: sum(b[h] * self.O[h][o] for h in HIDDEN) for o in obs_space(self.features)}

    def belief(self, keys: list) -> dict:
        """Belief at the current decision point given the observation keys so far."""
        b = dict(self.prior)
        for k, o in enumerate(keys):
            if k:
                b = self.predict(b)
            b = self.update(b, o)
        return b

    # --- values ---
    def exits(self, first: bool, last: bool) -> list:
        out = [a for a in self.actions if a != "continue" and not (a == "rollback" and first)]
        return (["continue"] if last else []) + out

    def exit_value(self, b: dict, a: str, first: bool, lam: float) -> float:
        return sum(b[h] * self.success[h][a] for h in HIDDEN) - lam * self.cost[(a, first)]

    def q_values(self, b: dict, first: bool, last: bool, lam: float, method: str = "exact") -> dict:
        q = {a: self.exit_value(b, a, first, lam) for a in self.exits(first, last)}
        if not last:
            if method == "exact":
                bp, cont = self.predict(b), 0.0
                for o, po in self.p_obs(bp).items():
                    if po > 0:
                        b2 = self.update(bp, o)
                        cont += po * max(self.exit_value(b2, a, False, lam) for a in self.exits(False, True))
            elif method == "qmdp":
                vh = {h: max(self.success[h][a] - lam * self.cost[(a, False)] for a in self.exits(False, True))
                      for h in HIDDEN}
                cont = sum(b[h] * sum(self.T[h][h2] * vh[h2] for h2 in HIDDEN) for h in HIDDEN)
            else:
                raise ValueError(method)
            q["continue"] = cont - lam * self.segment_cost
        return q


def fit(episodes: list[Episode], actions: tuple, features: tuple = MAIN_FEATURES,
        alpha: float = 1.0, beta: float = 2.0) -> Model:
    OBS = obs_space(features)
    pts_by_ep = [points(ep) for ep in episodes]
    labelled = []
    for pts in pts_by_ep:
        qs = [label(p) for p in pts]
        d = "hard" if any(q != "S" for q in qs) else "easy"
        labelled.append([(p, (d, q)) for p, q in zip(pts, qs)])
    flat = [x for ep in labelled for x in ep]
    obs_of = {id(p): tuple(feature(f, *p.raw) for f in features) for p, _ in flat}

    # prior at the first decision point
    first = Counter(h for ep in labelled for p, h in ep[:1])
    prior = _normalize({h: first[h] + alpha for h in HIDDEN})

    # O(o | h), shrunk toward O(o | q)
    n_qo = Counter((h[1], obs_of[id(p)]) for p, h in flat)
    n_ho = Counter((h, obs_of[id(p)]) for p, h in flat)
    O_q = {q: _normalize({o: n_qo[(q, o)] + alpha for o in OBS}) for q in STATUSES}
    O = {}
    for h in HIDDEN:
        n = sum(n_ho[(h, o)] for o in OBS)
        O[h] = {o: (n_ho[(h, o)] + beta * O_q[h[1]][o]) / (n + beta) for o in OBS}

    # T(h' | h, continue): consecutive decision points; d is static
    n_qq = Counter((a[1][1], b[1][1]) for ep in labelled for a, b in zip(ep, ep[1:]))
    n_hq = Counter((a[1], b[1][1]) for ep in labelled for a, b in zip(ep, ep[1:]))
    T_q = {q: _normalize({q2: n_qq[(q, q2)] + alpha for q2 in STATUSES}) for q in STATUSES}
    T = {}
    for h in HIDDEN:
        n = sum(n_hq[(h, q2)] for q2 in STATUSES)
        row = {(h[0], q2): (n_hq[(h, q2)] + beta * T_q[h[1]][q2]) / (n + beta) for q2 in STATUSES}
        T[h] = {h2: row.get(h2, 0.0) for h2 in HIDDEN}

    # P(success | h, a), shrunk toward P(success | q, a); stop is S by definition
    success = {h: {} for h in HIDDEN}
    for a in actions:
        for q in STATUSES:
            vals_q = [p.success[a] for p, h in flat if h[1] == q and a in p.success]
            pq = (sum(vals_q) + alpha) / (len(vals_q) + 2 * alpha)
            for d in DIFFICULTIES:
                vals = [p.success[a] for p, h in flat if h == (d, q) and a in p.success]
                success[(d, q)][a] = (sum(vals) + beta * pq) / (len(vals) + beta)
    for h in HIDDEN:
        if "stop" in actions:
            success[h]["stop"] = 1.0 if h[1] == "S" else 0.0

    # costs: by action and whether it is the first decision point (restart_full is longer at cp10)
    cost = {}
    for a in actions:
        allv = [p.cost[a] for p, _ in flat if a in p.cost] or [0.0]
        for f in (True, False):
            vals = [p.cost[a] for p, _ in flat if a in p.cost and p.first == f]
            cost[(a, f)] = mean(vals) if vals else mean(allv)
    segs = [p.segment_cost for p, _ in flat if not p.last]
    model = Model(actions, tuple(features), prior, O, T, success, cost, mean(segs) if segs else 0.0)
    model.labels = [(p.task_id, p.first, obs_of[id(p)], h) for p, h in flat]
    return model


class BeliefPolicy(Policy):
    """Act on the belief: exact two-level backward induction, or QMDP."""

    def __init__(self, model: Model, lam: float, method: str = "exact"):
        self.model, self.lam, self.method = model, lam, method
        self.name = f"pomdp-{method}"
        self._keys: list = []

    def act(self, obs: Observation) -> str:
        """Called once per decision point in order (policies.evaluate.rollout). The
        observations of earlier points are kept here; a call with no history starts a
        new episode."""
        first, last = not obs.history, is_last(obs)
        if first:
            self._keys = []
        if len(self._keys) != len(obs.history):
            raise RuntimeError("BeliefPolicy must see every decision point of an episode in order")
        self._keys.append(self.model.key(obs.submitted, obs.visible_pass, obs.visible_passed, obs.visible_tests))
        b = self.model.belief(self._keys)
        q = self.model.q_values(b, first, last, self.lam, self.method)
        best = max(q.values())
        tied = [a for a in PREFERENCE if a in q and q[a] >= best - 1e-9]
        return tied[0]


def _summarize(per_task: dict, choices: Counter, lambdas) -> dict:
    summary = {m: mean(t[m] for t in per_task.values()) for m in METRICS}
    summary["reward"] = {str(l): summary["success_fixed"] - l * summary["cost_usd"] for l in lambdas}
    return {"summary": summary, "per_task": per_task, "choices": dict(choices),
            "tasks": len(per_task), "episodes": len(per_task)}


def loto(episodes: list[Episode], actions: tuple, lam: float, method: str, lambdas=(0.0,),
         features: tuple = MAIN_FEATURES) -> dict:
    """Leave-one-task-out: fit on every other task, play on this one."""
    per_task, choices = {}, Counter()
    by_task = defaultdict(list)
    for ep in episodes:
        by_task[ep.task_id].append(ep)
    for task, eps in by_task.items():
        model = fit([e for e in episodes if e.task_id != task], actions, features)
        policy = BeliefPolicy(model, lam, method)
        rs = [rollout(policy, e) for e in eps]
        per_task[task] = {m: mean(r[m] for r in rs) for m in METRICS}
        choices.update(f"{r['action']}@{r['decision_point']}" for r in rs)
    return _summarize(per_task, choices, lambdas)


def oracle(episodes: list[Episode], lam: float, actions: tuple, lambdas=(0.0,)) -> dict:
    """Upper bound: the best one-recovery-choice strategy per episode, chosen with the
    held-out results (ties go to the cheaper one). Not a policy a controller could run."""

    class Plan(Policy):
        name = "oracle"

        def __init__(self, label, action):
            self.label, self.action = label, action

        def act(self, obs):
            return self.action if obs.label == self.label else "continue"

    per_task, choices = {}, Counter()
    for ep in episodes:
        best, best_r = None, None
        for i, cp in enumerate(ep.checkpoints):
            last = i + 1 == len(ep.checkpoints)
            for a in actions:
                if (a == "continue" and not last) or (cp["label"], a) not in ep.outcomes:
                    continue
                r = rollout(Plan(cp["label"], a), ep)
                v = (r["success_fixed"] - lam * r["cost_usd"], -r["cost_usd"])
                if best is None or v > best:
                    best, best_r = v, r
        per_task[ep.task_id] = {m: best_r[m] for m in METRICS}
        choices[f"{best_r['action']}@{best_r['decision_point']}"] += 1
    return _summarize(per_task, choices, lambdas)


def bootstrap(per_task: dict, lam: float, n: int = 2000, seed: int = 238) -> dict:
    """95% intervals over tasks (resampled with replacement) for success, cost and reward."""
    import random

    rng, tasks = random.Random(seed), sorted(per_task)
    draws = {"success_fixed": [], "cost_usd": [], "reward": []}
    for _ in range(n):
        sample = [per_task[rng.choice(tasks)] for _ in tasks]
        sf, c = mean(t["success_fixed"] for t in sample), mean(t["cost_usd"] for t in sample)
        draws["success_fixed"].append(sf)
        draws["cost_usd"].append(c)
        draws["reward"].append(sf - lam * c)
    out = {}
    for k, v in draws.items():
        v.sort()
        out[k] = [v[int(0.025 * n)], v[int(0.975 * n) - 1]]
    return out


def paired_bootstrap(a: dict, b: dict, lam: float, n: int = 2000, seed: int = 238) -> list:
    """95% interval of reward(a) - reward(b), resampling tasks (both policies on the same tasks)."""
    import random

    rng, tasks = random.Random(seed), sorted(a)
    diff = lambda t: (a[t]["success_fixed"] - lam * a[t]["cost_usd"]) - (b[t]["success_fixed"] - lam * b[t]["cost_usd"])
    v = sorted(mean(diff(rng.choice(tasks)) for _ in tasks) for _ in range(n))
    return [v[int(0.025 * n)], v[int(0.975 * n) - 1]]


# Observation ablations (issue #13: which observations matter). () = no observations:
# the policy acts on the prior and the dynamics alone.
ABLATIONS = {"none": (), "submitted": ("submitted",), "visible": ("visible",),
             "submitted+visible": ("submitted", "visible"), "visible3": ("visible3",),
             "submitted+visible3": ("submitted", "visible3")}


def load_episodes(runs, supplements) -> tuple[list[Episode], tuple]:
    episodes = [Episode.load(r, supplements_for(r, supplements)) for r in runs]
    extra = tuple(a for a in EXTRA_ACTIONS if episodes and all(has_action(e, a) for e in episodes))
    return episodes, ("continue", "reset_context", "rollback", "restart", "stop") + extra


def run_all(episodes, actions, lambdas) -> dict:
    extra = [a for a in actions if a in EXTRA_ACTIONS]
    base = evaluate(baselines(extra_actions=extra), episodes, lambdas)
    sweep, ablation = {}, {}
    for lam in lambdas:
        L = str(lam)
        sweep[L] = {m: loto(episodes, actions, lam, m, lambdas) for m in ("exact", "qmdp")}
        sweep[L]["oracle"] = oracle(episodes, lam, actions, lambdas)
        best_base = max(base, key=lambda p: base[p]["summary"]["reward"][L])
        for name, r in list(sweep[L].items()):
            r["ci"] = bootstrap(r["per_task"], lam)
            r["vs_best_baseline"] = {"baseline": best_base,
                                     "reward_diff_ci": paired_bootstrap(r["per_task"], base[best_base]["per_task"], lam)}
        ablation[L] = {}
        for name, feats in ABLATIONS.items():
            r = loto(episodes, actions, lam, "exact", lambdas, feats)
            ablation[L][name] = {"features": list(feats), "summary": r["summary"], "choices": r["choices"]}
    for name, r in base.items():
        r["ci"] = {str(l): bootstrap(r["per_task"], l) for l in lambdas}
    return {"actions": list(actions), "features": list(MAIN_FEATURES), "lambdas": list(lambdas),
            "baselines": base, "pomdp": sweep, "ablation": ablation,
            "baseline_frontier": frontier(base, lambdas)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--supplements", type=Path)
    ap.add_argument("--lambdas", nargs="*", type=float, default=[0.0, 1.0, 3.0, 10.0, 30.0, 100.0])
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    episodes, actions = load_episodes(args.runs, args.supplements)
    res = run_all(episodes, actions, args.lambdas)
    print(f"{len(episodes)} episodes; actions {actions}; observations {MAIN_FEATURES}")
    for lam in args.lambdas:
        L = str(lam)
        print(f"lambda={lam}")
        rows = [(n, r["summary"]) for n, r in res["baselines"].items()]
        rows += [(f"[pomdp-{m}]", res["pomdp"][L][m]["summary"]) for m in ("exact", "qmdp", "oracle")]
        for n, s in sorted(rows, key=lambda x: -x[1]["reward"][L]):
            print(f"  {n:38} reward {s['reward'][L]:7.4f}  success {s['success_fixed']:.3f}  "
                  f"cost ${s['cost_usd']:.4f}  tokens {s['tokens']:9.0f}")
        print("  ablation (exact):", {k: round(v["summary"]["reward"][L], 4) for k, v in res["ablation"][L].items()})
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
