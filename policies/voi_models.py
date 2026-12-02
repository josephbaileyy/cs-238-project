"""Plans, oracles and policies for the value-of-information analysis (policies/voi.py).
Offline, no model calls. AI-generated (Claude); see policies/README.md.

- `Plan` / `plans`: every terminal choice on an episode (continue along the base trajectory
  to decision point i, then one action there), with the held-out success AND the cost of
  each repeat, so a cross-fit oracle can be scored on a repeat it did not choose with.
- `oracle_in_sample` / `oracle_cross_fit`: the best plan per episode, optionally restricted
  to an action set ("all", "recovery" = continue + reset/rollback/restart/restart_full,
  "stop" = continue + stop).
- `Pt` / `decision_points`: the run-time signals at each decision point (what a deployed
  controller could see) and the true progress state (policies.progress.state_of: done /
  partial / none / broken), which only the perfect-state policies may read.
- Perfect-state policies: `TrueStatePolicy` (the progress-state POMDP's fitted model,
  policies.progress.fit, acting on the true state instead of a belief), `StopAtDone`, and
  `StateMap` (the best map from the state history to an action, fitted on a set of tasks).
- Six alternative formulations, ported from an exploratory script (Nov 30) and specified
  before their results were seen: stopNB, stopNB-rich, stopNB-seg (two-state done/not-done
  POMDPs with naive-Bayes observations), fqi-stop, fqi-full (fitted Q iteration, ridge),
  tasktype (a static hidden task type). Pure Python: the ridge solve is Gaussian elimination.
"""

from __future__ import annotations

import itertools
from collections import defaultdict
from dataclasses import dataclass, field
from statistics import mean, pstdev

from . import headroom, progress
from .baselines import Policy
from .evaluate import Episode
from .pomdp import PREFERENCE, is_last

RECOVERY = ("reset_context", "rollback", "restart", "restart_full")
ACTION_SETS = {"all": None, "recovery": frozenset(("continue",) + RECOVERY), "stop": frozenset(("continue", "stop"))}


def in_set(action: str, aset: str) -> bool:
    allowed = ACTION_SETS[aset]
    return allowed is None or action in allowed


def set_actions(actions, aset: str) -> tuple:
    """The dataset's actions that belong to an action set, in the dataset's order."""
    return tuple(a for a in actions if in_set(a, aset))


# --- plans and oracles -----------------------------------------------------------------

@dataclass
class Plan:
    i: int
    label: str
    action: str
    first: bool
    last: bool
    ys: list            # held-out success per repeat (stop: one outcome)
    costs: list         # base prefix + branch cost per repeat (USD)

    def __post_init__(self):
        self.success, self.cost = mean(self.ys), mean(self.costs)    # as rollout averages them

    @property
    def name(self) -> str:
        return f"{self.action}@{self.label}"

    def r(self, lam: float) -> float:
        """Expected reward, as policies.evaluate.rollout scores this plan."""
        return self.success - lam * self.cost

    def r_k(self, lam: float, k: int) -> float:
        j = k if len(self.ys) > 1 else 0
        return self.ys[j] - lam * self.costs[j]

    def r_not_k(self, lam: float, k: int) -> float:
        """Mean reward of the repeats other than k (a single-outcome plan uses its outcome)."""
        if len(self.ys) == 1:
            return self.r(lam)
        idx = [j for j in range(len(self.ys)) if j != k]
        return mean(self.ys[j] - lam * self.costs[j] for j in idx)


def plans(ep: Episode, actions) -> list[Plan]:
    """policies.headroom.plans (rollout-checked; rollback at the first point, which reuses
    restart's outcomes, appears once) with the per-repeat costs added."""
    out = []
    for hp in headroom.plans(ep, actions):
        cp = ep.checkpoints[hp.i]
        prefix = sum(e["cost_usd"] for e in ep.base_entries if e["step"] <= cp["step"])
        costs = [prefix + o.cost_usd for o in ep.outcomes[(hp.label, hp.action)]]
        if abs(mean(costs) - hp.cost) > 1e-12:
            raise AssertionError(f"{ep.task_id} {hp.name}: per-repeat costs do not average to the rollout cost")
        out.append(Plan(hp.i, hp.label, hp.action, hp.first, hp.last, list(hp.ys), costs))
    reps = {len(p.ys) for p in out if p.action != "stop"}
    if len(reps) != 1 or any(len(p.ys) != 1 for p in out if p.action == "stop"):
        # oracle_cross_fit <= oracle_in_sample is a theorem only when every rollout plan has
        # the same number of repeats and stop has one outcome (see oracle_cross_fit)
        raise AssertionError(f"{ep.task_id}: repeats per plan {sorted(reps)}; expected one count for every rollout plan")
    return out


def plan_in_set(p: Plan, aset: str) -> bool:
    """Continue is a terminal plan only at the last decision point (always-continue)."""
    if p.action == "continue":
        return p.last
    return in_set(p.action, aset)


def _pick(cands: list[Plan], score) -> Plan:
    best = max(score(p) for p in cands)
    tied = [p for p in cands if score(p) >= best - 1e-12]
    return min(tied, key=lambda p: p.cost)      # policies.pomdp.oracle: ties go to the cheaper plan


def oracle_in_sample(ps: list[Plan], lam: float, aset: str = "all") -> Plan:
    return _pick([p for p in ps if plan_in_set(p, aset)], lambda p: p.r(lam))


def oracle_cross_fit(ps: list[Plan], lam: float, aset: str = "all") -> dict:
    """Fold k chooses the plan with the best mean reward over the repeats != k and scores
    its repeat k; the value is the mean over folds (policies.headroom.cross_fit, with cost).

    It never exceeds the in-sample value of the same plans: with p* the in-sample best plan
    and K repeats, in each fold the chosen q has sum_{j != k} r_j(q) >= sum_{j != k} r_j(p*)
    and sum_j r_j(q) <= sum_j r_j(p*), so r_k(q) <= r_k(p*); a single-outcome plan (stop)
    chosen in a fold scores at most r_k(p*) by the same argument. Summing over folds gives
    mean_k r_k(choice_k) <= mean_k r_k(p*)."""
    cands = [p for p in ps if plan_in_set(p, aset)]
    K = max(len(p.ys) for p in cands)
    vals, picks = [], []
    for k in range(K):
        p = _pick(cands, lambda p, k=k: p.r_not_k(lam, k))
        vals.append(p.r_k(lam, k))
        picks.append(p.name)
    return {"value": mean(vals), "picks": picks}


# --- decision points ---------------------------------------------------------------------

@dataclass
class Pt:
    task: str
    label: str
    i: int
    first: bool
    last: bool              # known at decision time (policies.pomdp.is_last)
    f: dict                 # run-time signals
    state: str              # true progress state: only the perfect-state policies read it
    nxt: "Pt | None" = None
    extra: dict = field(default_factory=dict)

    @property
    def done(self) -> bool:
        return self.state == "done"


def _cmd_stats(msgs: list) -> tuple:
    steps = progress._steps(msgs)
    n = len(steps)
    nfail = sum(rc != 0 for _, rc, _ in steps)
    checks = [(c, rc, o) for c, rc, o in steps if progress.CHECK_CMD.search(c)]
    return n, nfail, len(checks)


def decision_points(ep: Episode) -> list[Pt]:
    """Run-time signals at each decision point, built on policies.progress.signals."""
    ppts = progress.points(ep)
    out, prev, hist = [], None, ()
    for i, (cp, pp) in enumerate(zip(ep.checkpoints, ppts)):
        obs = ep.observation(i, hist)
        hist += (obs.visible_pass,)
        n, nfail, nchk = _cmd_stats(cp.get("messages") or [])
        prefix = sum(e["cost_usd"] for e in ep.base_entries if e["step"] <= cp["step"])
        f = {"kind": cp.get("kind", "fixed"), "submitted": pp.obs["submitted"], "visible": str(pp.obs["visible"]),
             "momentum": pp.obs["momentum"], "check": pp.obs["check"], "step": cp["step"], "cost": prefix,
             "ncmd": n, "nfail": nfail, "nchk": nchk, "fail_rate": nfail / n if n else 0.0}
        if prev is None:
            f.update(seg_cost=prefix, seg_cmd=n, check_improved=False, prev_visible="none")
        else:
            f.update(seg_cost=prefix - prev.f["cost"], seg_cmd=n - prev.f["ncmd"],
                     check_improved=prev.f["check"] != "passed" and f["check"] == "passed",
                     prev_visible=prev.f["visible"])
        p = Pt(ep.task_id, cp["label"], i, i == 0, is_last(obs), f, pp.state)
        if prev is not None:
            prev.nxt = p
        out.append(p)
        prev = p
    # decision-time "last" must agree with the base path, and every episode has <= 2 points
    if not (out[-1].last and not any(p.last for p in out[:-1]) and len(out) <= 2):
        raise AssertionError(f"{ep.task_id}: unexpected decision-point structure {[(p.label, p.last) for p in out]}")
    return out


# --- policies built from per-episode decision functions ----------------------------------

class ByLabel(Policy):
    """Plays fn(obs) -> action on one episode (fn closes over that episode's points)."""

    def __init__(self, fn, name: str):
        self.fn, self.name = fn, name

    def act(self, obs):
        return self.fn(obs)


def _argpref(q: dict, tol: float = 1e-12) -> str:
    """Best action; ties (within tol) go to the least intervention (policies.pomdp.PREFERENCE)."""
    best = max(q.values())
    return next(a for a in PREFERENCE if a in q and q[a] >= best - tol)


# --- perfect-state policies -------------------------------------------------------------

class TrueStatePolicy(Policy):
    """The progress-state POMDP (policies.progress.Model, fitted by policies.progress.fit)
    with the belief replaced by the true state: b = 1 on the state at this decision point.
    Continue at a non-last point is valued as sum_s' T(s'|s) max_a Q_last(s', a) - lambda *
    segment cost, i.e. the next state will also be seen (the model's QMDP formula, which is
    exact when the state is observed). Same fit, costs and tie order as progress-exact, so the
    difference to progress-exact is the value of seeing the state instead of the signals."""

    def __init__(self, model: progress.Model, lam: float, state_by_label: dict, name: str = "true-state"):
        self.model, self.lam, self.state, self.name = model, lam, state_by_label, name

    def act(self, obs):
        first, last = not obs.history, is_last(obs)
        s = self.state[obs.label]
        b = {x: float(x == s) for x in progress.STATES}
        return _argpref(self.model.q_values(b, first, last, self.lam, "qmdp"), 1e-9)   # progress.ProgressPolicy's tolerance


class StopAtDone(Policy):
    """Stop at the first decision point whose true state is done, else always-continue."""
    name = "stop-at-first-done"

    def __init__(self, state_by_label: dict):
        self.state = state_by_label

    def act(self, obs):
        return "stop" if self.state[obs.label] == "done" else "continue"


def state_key(p: Pt) -> tuple:
    return (p.first, p.last, p.state)


def fit_map(items: list, kf, lam: float, aset: str) -> tuple[dict, dict]:
    """items: [(points, plans)] of training tasks. The exact best deterministic map from the
    key history to an action on these tasks (backward induction: second-point groups are
    nested in first-point groups). Unseen keys play continue."""
    g2 = defaultdict(lambda: defaultdict(float))
    for pts, ps in items:
        if len(pts) == 2:
            k = (kf(pts[0]), kf(pts[1]))
            for p in ps:
                if p.i == 1 and plan_in_set(p, aset):
                    g2[k][p.action] += p.r(lam)
    argmax = lambda d: max(PREFERENCE, key=lambda a: (d.get(a, float("-inf")), -PREFERENCE.index(a)))
    m2 = {k: argmax(d) for k, d in g2.items()}
    g1 = defaultdict(lambda: defaultdict(float))
    for pts, ps in items:
        k1 = kf(pts[0])
        for p in ps:
            if p.i == 0 and plan_in_set(p, aset):
                g1[k1][p.action] += p.r(lam)
        if len(pts) == 2:
            a2 = m2[(k1, kf(pts[1]))]
            g1[k1]["continue"] += next(p.r(lam) for p in ps if p.i == 1 and p.action == a2)
    m1 = {k: argmax(d) for k, d in g1.items()}
    return m1, m2


def map_policy(m1: dict, m2: dict, kf, pts: list[Pt], name: str) -> Policy:
    by_label = {p.label: p for p in pts}

    def fn(obs):
        p = by_label[obs.label]
        if p.i == 0:
            return m1.get(kf(p), "continue")
        return m2.get((kf(pts[0]), kf(p)), "continue")
    return ByLabel(fn, name)


# --- alternative formulations (exploratory script, Nov 30) ---------------------------------

A_NB, BETA = 0.5, 2.0
VARIANTS = ("stopNB", "stopNB-rich", "stopNB-seg", "fqi-stop", "fqi-full", "tasktype")
VARIANT_SET = {"stopNB": "stop", "stopNB-rich": "stop", "stopNB-seg": "stop", "fqi-stop": "stop",
               "fqi-full": "all", "tasktype": "all"}


def tertile_cuts(vals) -> tuple:
    v = sorted(vals)
    return (v[len(v) // 3], v[2 * len(v) // 3]) if v else (0, 0)


def bucket(x, cuts) -> int:
    return 0 if x <= cuts[0] else 1 if x <= cuts[1] else 2


def make_obs(train_pts: list[Pt], kind: str):
    """Observation encoders; the tertile cuts come from the training points only."""
    cc = tertile_cuts([p.f["cost"] for p in train_pts])
    fr = tertile_cuts([p.f["fail_rate"] for p in train_pts])
    later = [p for p in train_pts if not p.first]
    sc = tertile_cuts([p.f["seg_cost"] for p in later])
    sm = tertile_cuts([p.f["seg_cmd"] for p in later])

    def core(p):
        return {"submitted": p.f["submitted"], "visible": p.f["visible"], "check": p.f["check"],
                "momentum": p.f["momentum"], "kind": p.f["kind"]}

    if kind == "core":
        return core
    if kind == "rich":
        return lambda p: {**core(p), "stepb": min(p.f["step"] // 10, 2), "costb": bucket(p.f["cost"], cc),
                          "failb": bucket(p.f["fail_rate"], fr), "anychk": p.f["nchk"] > 0}
    if kind == "seg":
        def f(p):
            o = core(p)
            if not p.first:
                o.update(chk_up=p.f["check_improved"], segc=bucket(p.f["seg_cost"], sc),
                         segm=bucket(p.f["seg_cmd"], sm), prev_vis=p.f["prev_visible"])
            return o
        return f
    if kind == "type":
        return lambda p: {"visible": p.f["visible"], "submitted": p.f["submitted"], "check": p.f["check"],
                          "momentum": p.f["momentum"], "costb": bucket(p.f["cost"], cc),
                          "failb": bucket(p.f["fail_rate"], fr)}
    raise ValueError(kind)


class NB:
    """P(o | s, position) = prod_f P(o_f | s, position), add-A_NB smoothing over the values seen."""

    def __init__(self, rows, states):
        self.states = states
        self.vals = defaultdict(set)
        self.cnt, self.tot = defaultdict(float), defaultdict(float)
        self._f: dict = {}
        for _, _, o in rows:
            for k, v in o.items():
                self.vals[k].add(v)
        for s, pos, o in rows:
            for k, v in o.items():
                self.cnt[(pos, s, k, v)] += 1
                self.tot[(pos, s, k)] += 1

    def factor(self, s, pos, k, v) -> float:
        """P(o_k = v | s, position); a value never seen in training adds one to the value count."""
        key = (pos, s, k, v)
        f = self._f.get(key)
        if f is None:
            n = len(self.vals[k]) + (v not in self.vals[k])
            f = self._f[key] = (self.cnt.get(key, 0.0) + A_NB) / (self.tot.get((pos, s, k), 0.0) + A_NB * n)
        return f

    def lik(self, s, pos, o) -> float:
        out = 1.0
        for k, v in o.items():
            out *= self.factor(s, pos, k, v)
        return out

    def space(self, keys):
        ks = sorted(keys)
        for combo in itertools.product(*[sorted(self.vals[k], key=str) for k in ks]):
            yield dict(zip(ks, combo))


def _norm(d: dict) -> dict:
    z = sum(d.values())
    return {k: v / z for k, v in d.items()} if z > 0 else {k: 1 / len(d) for k in d}


def fit_stop(train: list, obsf, lam: float):
    """Hidden {D done, N not}; actions {continue, stop}; NB observations; T(s'|s, continue)
    counted; exact two-level backward induction over the belief."""
    S = ("D", "N")
    st = lambda p: "D" if p.done else "N"
    nb = NB([(st(p), "first" if p.first else "later", obsf(p)) for pts, _ in train for p in pts], S)
    prior = _norm({s: A_NB + sum(st(pts[0]) == s for pts, _ in train) for s in S})
    T = {s: _norm({s2: A_NB + sum(st(p) == s and st(p.nxt) == s2 for pts, _ in train for p in pts if p.nxt)
                   for s2 in S}) for s in S}
    cs, cc = defaultdict(list), []
    for pts, ps in train:
        for p in ps:
            if p.action == "continue" and p.last:
                pt = pts[p.i]
                cs[st(pt)].append(mean(p.ys))
                cc.append(p.cost - pt.f["cost"])
    allc = [x for v in cs.values() for x in v]
    succ = {s: (sum(cs[s]) + BETA * mean(allc)) / (len(cs[s]) + BETA) for s in S}
    ccost = mean(cc)
    seg = mean([p.nxt.f["cost"] - p.f["cost"] for pts, _ in train for p in pts if p.nxt])
    extra_keys = {"chk_up", "segc", "segm", "prev_vis"} & set(nb.vals)

    def last_q(b):
        return {"continue": sum(b[s] * succ[s] for s in S) - lam * ccost, "stop": b["D"]}

    def decide(seen, first, last):
        b = dict(prior)
        for k, o in enumerate(seen):
            if k:
                b = {s2: sum(b[s] * T[s][s2] for s in S) for s2 in S}
            b = _norm({s: b[s] * nb.lik(s, "first" if k == 0 else "later", o) for s in S})
        if last:
            return _argpref(last_q(b))
        bp = {s2: sum(b[s] * T[s][s2] for s in S) for s2 in S}
        cont = 0.0
        for o in nb.space(set(seen[-1]) | extra_keys):
            po = sum(bp[s] * nb.lik(s, "later", o) for s in S)
            if po > 0:
                b2 = _norm({s: bp[s] * nb.lik(s, "later", o) for s in S})
                cont += po * max(last_q(b2).values())
        return _argpref({"stop": b["D"], "continue": cont - lam * seg})

    return decide


def seq_policy(decide, obsf, pts: list[Pt], name: str) -> Policy:
    by = {p.label: p for p in pts}

    def fn(obs):
        p = by[obs.label]
        return decide([obsf(q) for q in pts[: p.i + 1]], p.first, p.last)
    return ByLabel(fn, name)


# fitted Q iteration ------------------------------------------------------------------------

CATS = {"submitted": (False, True), "visible": ("True", "False", "no_tests"), "check": ("passed", "failed", "none"),
        "momentum": ("editing", "idle", "looping"), "kind": ("fixed", "early_submit", "early_exit")}


def xvec(p: Pt) -> list[float]:
    v = [float(p.f[k] == c) for k, cs in CATS.items() for c in cs]
    v += [p.f["step"] / 30, p.f["cost"], p.f["fail_rate"], float(p.f["nchk"] > 0), p.f["seg_cmd"] / 30,
          float(p.f["check_improved"]), float(p.first)]
    return v


def solve(A: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting (A is small and positive definite here)."""
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[piv] = M[piv], M[c]
        for r in range(c + 1, n):
            f = M[r][c] / M[c][c]
            if f:
                for j in range(c, n + 1):
                    M[r][j] -= f * M[c][j]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (M[r][n] - sum(M[r][j] * x[j] for j in range(r + 1, n))) / M[r][r]
    return x


class Ridge:
    """Ridge regression on standardized features (population sd + 1e-9), intercept = mean(y)."""

    def __init__(self, X: list[list[float]], y: list[float], alpha: float = 2.0):
        d = len(X[0])
        self.mu = [mean(r[j] for r in X) for j in range(d)]
        self.sd = [pstdev([r[j] for r in X]) + 1e-9 for j in range(d)]
        Z = [[(r[j] - self.mu[j]) / self.sd[j] for j in range(d)] for r in X]
        self.b0 = mean(y)
        yc = [v - self.b0 for v in y]
        A = [[sum(z[i] * z[j] for z in Z) + (alpha if i == j else 0.0) for j in range(d)] for i in range(d)]
        self.w = solve(A, [sum(z[i] * t for z, t in zip(Z, yc)) for i in range(d)])

    def __call__(self, x: list[float]) -> float:
        return self.b0 + sum((x[j] - self.mu[j]) / self.sd[j] * self.w[j] for j in range(len(x)))


def fit_fqi(train: list, lam: float, actions):
    """Targets on the rollout scale (total reward). Last points: Q_last(x, a) per exit a.
    First non-last points: Q_first(x, a) per exit a, and Q_first(x, continue) regressed on
    the predicted max_a Q_last(x_next, a)."""
    lastX, lastY, firstX, firstY = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    for pts, ps in train:
        for p in ps:
            if p.action not in actions:
                continue
            pt = pts[p.i]
            (lastX if pt.last else firstX)[p.action].append(xvec(pt))
            (lastY if pt.last else firstY)[p.action].append(p.r(lam))
    Ql = {a: Ridge(lastX[a], lastY[a]) for a in lastX}
    cx, cy = [], []
    for pts, ps in train:
        if len(pts) == 2:
            x2 = xvec(pts[1])
            cx.append(xvec(pts[0]))
            cy.append(max(Ql[a](x2) for a in Ql))
    Qf = {a: Ridge(firstX[a], firstY[a]) for a in firstX if a != "rollback"}
    Qf["continue"] = Ridge(cx, cy)

    def decide(pt: Pt) -> str:
        Q = Ql if pt.last else Qf
        return _argpref({a: m(xvec(pt)) for a, m in Q.items() if not (pt.first and a == "rollback")})
    return decide


# task-type POMDP -----------------------------------------------------------------------------

TYPES = ("early", "recover", "cont", "hopeless")


def task_type(pts: list[Pt], ps: list[Plan]) -> str:
    if pts[0].done:
        return "early"
    ac = next(mean(p.ys) for p in ps if p.action == "continue" and p.last)
    best_rec = max(mean(p.ys) for p in ps if p.action not in ("continue", "stop"))
    if best_rec - ac >= 1 / 3 - 1e-9:
        return "recover"
    return "cont" if ac >= 1 / 3 - 1e-9 else "hopeless"


def fit_type(train: list, obsf, lam: float):
    """Static hidden type from the task's outcome profile; NB observations; every action;
    exact two-level backward induction over the belief."""
    z_of = [task_type(pts, ps) for pts, ps in train]
    nb = NB([(z, "first" if p.first else "later", obsf(p)) for (pts, _), z in zip(train, z_of) for p in pts], TYPES)
    prior = _norm({z: A_NB + z_of.count(z) for z in TYPES})
    R, allr = defaultdict(list), defaultdict(list)
    for (pts, ps), z in zip(train, z_of):
        for p in ps:
            slot = (pts[p.i].first, pts[p.i].last)
            R[(z, slot, p.action)].append(p.r(lam))
            allr[(slot, p.action)].append(p.r(lam))

    pool = {k: mean(v) for k, v in allr.items()}
    table = {(z, slot, a): (sum(R.get((z, slot, a), ())) + BETA * pool[(slot, a)]) / (len(R.get((z, slot, a), ())) + BETA)
             for (slot, a) in allr for z in TYPES}
    val = lambda z, slot, a: table[(z, slot, a)]
    acts = lambda slot: [a for (s, a) in allr if s == slot and not (slot[0] and a == "rollback")]

    def decide(seen, first, last):
        b = dict(prior)
        for k, o in enumerate(seen):
            b = _norm({z: b[z] * nb.lik(z, "first" if k == 0 else "later", o) for z in TYPES})
        slot = (first, last)
        q = {a: sum(b[z] * val(z, slot, a) for z in TYPES) for a in acts(slot)}
        if not last:
            cont, s2 = 0.0, (False, True)
            for o in nb.space(seen[-1].keys()):
                po = sum(b[z] * nb.lik(z, "later", o) for z in TYPES)
                if po > 0:
                    b2 = _norm({z: b[z] * nb.lik(z, "later", o) for z in TYPES})
                    cont += po * max(sum(b2[z] * val(z, s2, a) for z in TYPES) for a in acts(s2))
            q["continue"] = cont
        # A slot no training task reached (DeepSWE: one task submits before its first decision point,
        # so first = last there): no estimates, so don't intervene.
        return _argpref(q) if q else "continue"
    return decide


def make_variant(variant: str, train: list, lam: float, actions):
    """Fit one alternative formulation on train = [(points, plans)]; return pts -> Policy."""
    tp = [p for pts, _ in train for p in pts]
    if variant.startswith("stopNB"):
        obsf = make_obs(tp, {"stopNB": "core", "stopNB-rich": "rich", "stopNB-seg": "seg"}[variant])
        d = fit_stop(train, obsf, lam)
        return lambda pts: seq_policy(d, obsf, pts, variant)
    if variant.startswith("fqi"):
        acts = ("continue", "stop") if variant == "fqi-stop" else tuple(actions)
        d = fit_fqi(train, lam, acts)

        def mk(pts):
            by = {p.label: p for p in pts}
            return ByLabel(lambda obs: d(by[obs.label]), variant)
        return mk
    if variant == "tasktype":
        obsf = make_obs(tp, "type")
        d = fit_type(train, obsf, lam)
        return lambda pts: seq_policy(d, obsf, pts, variant)
    raise ValueError(variant)
