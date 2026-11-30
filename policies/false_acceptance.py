"""Penalizing false acceptance, with a "flag" (abstain) action (Nov 30). Offline, no model calls.
AI-generated (Claude). Implements the pre-registration docs/FALSE_ACCEPTANCE_PLAN.md exactly;
anything beyond it is written to the report's "Exploratory" section.

    python -m policies.false_acceptance        # -> results/false_acceptance/{REPORT.md,results.json}

Reward per episode: R = S - c*FA - lambda*cost.
- accept (any existing terminal action): S = held-out success of the final state (mean over the
  action's repeats, as policies.evaluate.rollout), FA = 1 - S, cost = prefix + mean branch cost.
- flag: S = 0, FA = 0, cost = the base trajectory's cost so far; no rollout.
At c = 0 this is the existing reward (tested).
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, fields
from pathlib import Path
from statistics import mean

from . import headroom, progress
from .baselines import Policy, baselines
from .evaluate import Episode, _read_json, _rows, _tokens, has_visible_tests, rollout
from .pomdp import EXTRA_ACTIONS, PREFERENCE, is_last

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "results" / "false_acceptance"
FLAG = "flag"
CS = (0.0, 0.5, 1.0, 2.0, 4.0)
LAMBDAS = (0.0, 10.0)
PRIMARY = (1.0, 0.0)                      # (c, lambda) of the primary and confirmation tests
DEV = ("nov25-dev", "swepro-hard", "swepro-hard2")
HELDOUT = ("nov25-heldout", "swepro-heldout")
FIT_ON = {"nov25-heldout": "nov25-dev", "swepro-heldout": "swepro-hard2"}   # as policies.progress --test
PRO_PAIR = ("swepro-hard", "swepro-hard2")   # the same 24 tasks at two output caps
N_BOOT, SEED = 2000, 238
FLAG_PREFERENCE = PREFERENCE + (FLAG,)     # flag loses every tie
METRICS = ("success_fixed", "fa", "flagged", "cost_usd", "tokens", "fa_visible")


def key(c: float, lam: float) -> str:
    return f"c={c:g},lam={lam:g}"


# --- playing a policy with the flag action ------------------------------------------------------

class _Replay(Policy):
    """Continue on the base path to `label`, then take `action` (to reuse evaluate.rollout)."""

    def __init__(self, label: str, action: str):
        self.label, self.action, self.name = label, action, f"{action}@{label}"

    def act(self, obs):
        return self.action if obs.label == self.label else "continue"


def _prefix(ep: Episode, step: int) -> list:
    return [e for e in ep.base_entries if e["step"] <= step]


def flag_record(ep: Episode, i: int) -> dict:
    cp = ep.checkpoints[i]
    pre = _prefix(ep, cp["step"])
    return {"task_id": ep.task_id, "decision_point": cp["label"], "action": FLAG, "success_fixed": 0.0,
            "fa": 0.0, "flagged": 1.0, "fa_visible": 0.0, "cost_usd": sum(e["cost_usd"] for e in pre),
            "tokens": _tokens(pre)}


def play(policy: Policy, ep: Episode) -> dict:
    """policies.evaluate.rollout plus the flag action. A non-flag terminal choice is scored by
    evaluate.rollout itself (replayed), so c = 0 reproduces the existing numbers exactly."""
    history: tuple = ()
    for i, cp in enumerate(ep.checkpoints):
        obs = ep.observation(i, history)
        a = policy.act(obs)
        if a == FLAG:
            return flag_record(ep, i)
        if a == "continue" and not obs.is_last:
            history += (obs.visible_pass,)
            continue
        r = rollout(_Replay(cp["label"], a), ep)
        return {"task_id": ep.task_id, "decision_point": cp["label"], "action": a,
                "success_fixed": r["success_fixed"], "fa": 1.0 - r["success_fixed"], "flagged": 0.0,
                "fa_visible": r["false_acceptance"], "cost_usd": r["cost_usd"], "tokens": r["tokens"]}
    raise ValueError(f"{ep.run_dir}: no decision points")


def per_task(records: list[dict]) -> dict:
    by = defaultdict(list)
    for r in records:
        by[r["task_id"]].append(r)
    return {t: {m: mean(r[m] for r in rs) for m in METRICS} for t, rs in by.items()}


def reward(pt: dict, c: float, lam: float) -> dict:
    """task -> R = S - c*FA - lambda*cost."""
    return {t: v["success_fixed"] - c * v["fa"] - lam * v["cost_usd"] for t, v in pt.items()}


def summarize(pt: dict) -> dict:
    return {m: mean(v[m] for v in pt.values()) for m in METRICS}


# --- run-time signals ------------------------------------------------------------------------------

def signals(ep: Episode) -> dict:
    """label -> progress.signals (momentum, check, submitted, visible) at each decision point."""
    manifest = json.loads((ep.run_dir / "manifest.json").read_text())
    return progress.signals(ep, manifest.get("base_commit") or "image")


def visible_ok(v) -> bool:
    return v is True or v == "no_tests"


class FlagRule(Policy):
    """Always-continue, but at the last decision point (known at decision time) flag when
    `cond(signals at that point)` holds."""

    def __init__(self, name: str, cond, sig: dict):
        self.name, self.cond, self.sig = name, cond, sig

    def act(self, obs):
        if is_last(obs) and self.cond(self.sig[obs.label]):
            return FLAG
        return "continue"


RULES = {   # pre-registered (docs/FALSE_ACCEPTANCE_PLAN.md, R1-R5)
    "R1 flag-unless-check-passed": lambda s: s["check"] != "passed",
    "R2 flag-unless-visible-ok": lambda s: not visible_ok(s["visible"]),
    "R3 flag-unless-check-or-visible": lambda s: not (s["check"] == "passed" or visible_ok(s["visible"])),
    "R4 flag-unless-check-and-visible": lambda s: not (s["check"] == "passed" and visible_ok(s["visible"])),
    "R5 flag-unless-submitted": lambda s: not s["submitted"],
}


class AlwaysFlag(Policy):
    name = "always-flag"

    def act(self, obs):
        return FLAG


# --- end-of-run gates (G1-G3) ----------------------------------------------------------------------

def _trajectory(run_dir: Path, name: str) -> dict:
    for suf in (".json", ".json.gz"):
        p = run_dir / "trajectories" / f"{name}{suf}"
        if p.exists():
            return _read_json(p)
    raise FileNotFoundError(f"{run_dir}/trajectories/{name}")


def end_check(messages: list) -> str:
    """The last test/build command in the final WINDOW agent turns: passed / failed / none."""
    turns, seen, start = progress._turns(messages), 0, len(messages)
    skip = max(0, turns - progress.WINDOW)
    for j, m in enumerate(messages):
        if m.get("role") == "assistant":
            if seen == skip:
                start = j
                break
            seen += 1
    check = "none"
    for c, rc, o in progress._steps(messages[start:]):
        if progress.CHECK_CMD.search(c):
            check = "failed" if rc != 0 or progress.FAIL_OUT.search(o) else "passed"
    return check


def end_signals(ep: Episode) -> list[dict]:
    """Per repeat of continue@last (always-continue's final state): held-out y and end signals."""
    label = ep.checkpoints[-1]["label"]
    rows = sorted((r for r in _rows(ep.run_dir) if r["decision_point"] == label and r["action"] == "continue"),
                  key=lambda r: r["repeat"])
    outs = ep.outcomes[(label, "continue")]
    assert len(rows) == len(outs) and not any(r.get("reused_from") for r in rows), ep.run_dir
    tests = has_visible_tests(ep.checkpoints[0].get("visible") or {})
    out = []
    for r, o in zip(rows, outs):
        assert bool(r["heldout"]["all_passed_fixed"]) == o.success_fixed
        traj = _trajectory(ep.run_dir, f"{label}-continue-r{r['repeat']}")
        out.append({"y": float(o.success_fixed), "check": end_check(traj.get("messages") or []),
                    "visible": bool((r.get("visible") or {}).get("all_passed")) if tests else "no_tests",
                    "submitted": r.get("exit_status") == "Submitted"})
    return out


GATES = {   # pre-registered (G1-G3): flag the final state when the condition holds
    "G1 gate-check": lambda s: s["check"] != "passed",
    "G2 gate-visible": lambda s: not visible_ok(s["visible"]),
    "G3 gate-submitted": lambda s: not s["submitted"],
}


def gate_record(ep: Episode, ac: dict, ends: list[dict], cond) -> dict:
    """Always-continue's record, with each repeat's final state flagged when cond holds (after
    paying for it). ac: always-continue's play() record on ep."""
    flags = [1.0 if cond(s) else 0.0 for s in ends]
    S = mean(s["y"] * (1 - f) for s, f in zip(ends, flags))
    FA = mean((1 - s["y"]) * (1 - f) for s, f in zip(ends, flags))
    assert abs(mean(s["y"] for s in ends) - ac["success_fixed"]) < 1e-12
    FAv = mean(float(s["visible"] is True and s["y"] < 0.5) * (1 - f) for s, f in zip(ends, flags))
    return {**ac, "action": "continue+gate", "success_fixed": S, "fa": FA, "flagged": mean(flags), "fa_visible": FAv}


# --- progress POMDP + flag ----------------------------------------------------------------------------

@dataclass
class FlagModel(progress.Model):
    c: float = 0.0

    @classmethod
    def of(cls, m: progress.Model, c: float) -> "FlagModel":
        return cls(**{f.name: getattr(m, f.name) for f in fields(progress.Model)}, c=c)

    def exits(self, first: bool, last: bool) -> list:
        return super().exits(first, last) + [FLAG]

    def p_pass(self, b: dict, a: str, first: bool) -> float:
        return sum(b[s] * self.success[(s, a, first)] for s in progress.STATES)

    def exit_value(self, b: dict, a: str, first: bool, lam: float) -> float:
        if a == FLAG:
            return 0.0
        return (1 + self.c) * self.p_pass(b, a, first) - self.c - lam * self.cost[(a, first)]

    def q_values(self, b: dict, first: bool, last: bool, lam: float, method: str = "exact") -> dict:
        q = {a: self.exit_value(b, a, first, lam) for a in self.exits(first, last)}
        if not last:
            later = self.exits(False, True)
            if method == "exact":
                bp, cont = self.predict(b), 0.0
                for o in self.obs_space():
                    po = sum(bp[s] * self.likelihood(s, o) for s in progress.STATES)
                    if po > 0:
                        b2 = self.update(bp, o)
                        cont += po * max(self.exit_value(b2, a, False, lam) for a in later)
            elif method == "qmdp":
                one = lambda s, a: (0.0 if a == FLAG else (1 + self.c) * self.success[(s, a, False)] - self.c
                                    - lam * self.cost[(a, False)])
                v = {s: max(one(s, a) for a in later) for s in progress.STATES}
                cont = sum(b[s] * sum(self.T[s][s2] * v[s2] for s2 in progress.STATES) for s in progress.STATES)
            else:
                raise ValueError(method)
            q["continue"] = cont - lam * self.segment_cost
        return q


class FlagPOMDP(Policy):
    def __init__(self, model: FlagModel, lam: float, method: str, obs_by_label: dict):
        self.model, self.lam, self.method, self.obs = model, lam, method, obs_by_label
        self.name, self._seen = f"pomdp+flag-{method}", []

    def act(self, obs) -> str:
        first, last = not obs.history, is_last(obs)
        if first:
            self._seen = []
        self._seen.append(self.obs[obs.label])
        q = self.model.q_values(self.model.belief(self._seen), first, last, self.lam, self.method)
        best = max(q.values())
        return next(a for a in FLAG_PREFERENCE if a in q and q[a] >= best - 1e-9)


# --- oracles ----------------------------------------------------------------------------------------

@dataclass
class Plan:
    name: str
    flag: bool
    ys: list          # held-out success per repeat ([0] for flag)
    costs: list       # prefix + branch cost per repeat (USD)

    def r1(self, y, cost, c, lam):
        return -lam * cost if self.flag else y - c * (1 - y) - lam * cost

    def value(self, c, lam, idx=None):
        idx = range(len(self.ys)) if idx is None else idx
        return mean(self.r1(self.ys[j], self.costs[j], c, lam) for j in idx)


def plans(ep: Episode, actions: tuple) -> list[Plan]:
    """headroom.plans (every (decision point, action), rollback at the first point dropped) with
    per-repeat costs, plus flag at every decision point."""
    out = []
    for hp in headroom.plans(ep, actions):
        cp = ep.checkpoints[hp.i]
        pre = sum(e["cost_usd"] for e in _prefix(ep, cp["step"]))
        costs = [pre + o.cost_usd for o in ep.outcomes[(hp.label, hp.action)]]
        assert abs(mean(costs) - hp.cost) < 1e-12
        out.append(Plan(hp.name, False, list(hp.ys), costs))
    for i, cp in enumerate(ep.checkpoints):
        out.append(Plan(f"{FLAG}@{cp['label']}", True, [0.0], [flag_record(ep, i)["cost_usd"]]))
    return out


def _pick(ps: list[Plan], score) -> Plan:
    best = max(score(p) for p in ps)
    tied = [p for p in ps if score(p) >= best - 1e-12]
    return min(tied, key=lambda p: (mean(p.costs), p.flag))   # cheaper, then non-flag


def oracle_in_sample(ps: list[Plan], c: float, lam: float) -> tuple[float, str]:
    p = _pick(ps, lambda p: p.value(c, lam))
    return p.value(c, lam), p.name


def oracle_cross_fit(ps: list[Plan], c: float, lam: float) -> float:
    """Choose on the repeats != k, score repeat k, mean over k (single-outcome plans: both)."""
    K = max(len(p.ys) for p in ps)
    vals = []
    for k in range(K):
        rest = lambda p: [j for j in range(len(p.ys)) if j != k] if len(p.ys) > 1 else [0]
        p = _pick(ps, lambda p: p.value(c, lam, rest(p)))
        vals.append(p.value(c, lam, [k if len(p.ys) > 1 else 0]))
    return mean(vals)


# --- bootstrap ------------------------------------------------------------------------------------------

def ci(d: dict, n: int = N_BOOT, seed: int = SEED) -> list:
    """Paired 95% interval of mean_t d[t], resampling tasks (as policies.pomdp.paired_bootstrap)."""
    rng, tasks = random.Random(seed), sorted(d)
    v = sorted(mean(d[rng.choice(tasks)] for _ in tasks) for _ in range(n))
    return [v[int(0.025 * n)], v[int(0.975 * n) - 1]]


def pooled(diffs: dict, names: tuple, n: int = N_BOOT, seed: int = SEED) -> dict:
    """Equal-weight mean over datasets of mean_t diffs[name][t], with a stratified bootstrap: one
    stratum per dataset, except the two SWE-bench Pro dev sets, whose tasks are drawn together."""
    strata, done = [], set()
    for nm in names:
        if nm in done:
            continue
        group = PRO_PAIR if nm in PRO_PAIR and all(p in names for p in PRO_PAIR) else (nm,)
        tasks = sorted(diffs[group[0]])
        assert all(sorted(diffs[g]) == tasks for g in group), f"task ids differ across {group}"
        strata.append((group, tasks))
        done |= set(group)
    point = mean(mean(diffs[nm].values()) for nm in names)
    rng, draws = random.Random(seed), []
    for _ in range(n):
        tot = 0.0
        for group, tasks in strata:
            pick = [rng.choice(tasks) for _ in tasks]
            tot += sum(mean(diffs[g][t] for t in pick) for g in group)
        draws.append(tot / len(names))
    draws.sort()
    return {"diff": point, "ci": [draws[int(0.025 * n)], draws[int(0.975 * n) - 1]]}


def single(d: dict) -> dict:
    return {"diff": mean(d.values()), "ci": ci(d)}


def sub(a: dict, b: dict) -> dict:
    assert set(a) == set(b)
    return {t: a[t] - b[t] for t in a}


# --- calibration --------------------------------------------------------------------------------------

def auc(scores: list, ys: list) -> float | None:
    pos = [s for s, y in zip(scores, ys) if y >= 0.5]
    neg = [s for s, y in zip(scores, ys) if y < 0.5]
    if not pos or not neg:
        return None
    return sum((p > q) + 0.5 * (p == q) for p in pos for q in neg) / (len(pos) * len(neg))


def calib(preds: list, ys: list, base: list) -> dict:
    bins = [(0.0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.0001)]
    return {"n_repeats": len(ys), "auc": auc(preds, ys),
            "brier": mean((p - y) ** 2 for p, y in zip(preds, ys)),
            "brier_base_rate": mean((p - y) ** 2 for p, y in zip(base, ys)),
            "reliability": [{"bin": f"[{lo:.1f}, {min(hi, 1):.1f}]", "n": len(sel), "mean_pred": mean(p for p, _ in sel),
                             "mean_pass": mean(y for _, y in sel)}
                            for lo, hi in bins for sel in [[(p, y) for p, y in zip(preds, ys) if lo <= p < hi]] if sel]}


# --- the analysis ---------------------------------------------------------------------------------------

def load(name: str) -> dict:
    ds = headroom.dataset(name)
    eps = ds["episodes"]
    assert len({e.task_id for e in eps}) == len(eps), f"{name}: expected one episode per task"
    ds["points"] = {id(e): progress.points(e) for e in eps}
    ds["signals"] = {id(e): signals(e) for e in eps}
    ds["ends"] = {id(e): end_signals(e) for e in eps}
    return ds


def fixed_policies(ds: dict) -> dict:
    """Records (independent of c, lambda) for every non-POMDP policy: name -> per-task metrics."""
    eps = ds["episodes"]
    extra = [a for a in ds["actions"] if a in EXTRA_ACTIONS]
    out = {"baselines": {}, "rules": {}}
    for pol in baselines(extra_actions=extra):
        out["baselines"][pol.name] = per_task([play(pol, e) for e in eps])
    out["rules"]["always-flag"] = per_task([play(AlwaysFlag(), e) for e in eps])
    for nm, cond in RULES.items():
        out["rules"][nm] = per_task([play(FlagRule(nm, cond, ds["signals"][id(e)]), e) for e in eps])
    ac = {id(e): play(baselines()[0], e) for e in eps}
    for nm, cond in GATES.items():
        out["rules"][nm] = per_task([gate_record(e, ac[id(e)], ds["ends"][id(e)], cond) for e in eps])
    return out


def pomdp_fits(ds: dict, train: dict | None) -> dict:
    """task -> fitted progress.Model: leave-one-task-out on ds, or (train given) one fit on train."""
    if train is not None:
        m = progress.fit([p for e in train["episodes"] for p in train["points"][id(e)]], train["actions"])
        return {e.task_id: m for e in ds["episodes"]}
    eps = ds["episodes"]
    return {e.task_id: progress.fit([p for o in eps if o.task_id != e.task_id for p in ds["points"][id(o)]],
                                    ds["actions"]) for e in eps}


def play_pomdp(ds: dict, fits: dict, c: float, lam: float, method: str) -> tuple[dict, dict]:
    recs = []
    for e in ds["episodes"]:
        pol = FlagPOMDP(FlagModel.of(fits[e.task_id], c), lam, method, {p.label: p.obs for p in ds["points"][id(e)]})
        recs.append(play(pol, e))
    return per_task(recs), dict(Counter(f"{r['action']}@{'last' if r['decision_point'] == ep.checkpoints[-1]['label'] else 'first'}"
                                        for r, ep in zip(recs, ds["episodes"])))


def calibration(ds: dict, fits: dict) -> dict:
    """At the last decision point: P(pass of continue@last | run-time signals), leave-one-task-out."""
    eps = ds["episodes"]
    rows = []   # (task, pomdp P-hat, signals at the last point, [y per repeat], end signals)
    for e in eps:
        pts = ds["points"][id(e)]
        m = fits[e.task_id]
        b = m.belief([p.obs for p in pts])
        last = pts[-1]
        rows.append({"task": e.task_id, "pomdp": sum(b[s] * m.success[(s, "continue", last.first)] for s in progress.STATES),
                     "sig": ds["signals"][id(e)][last.label], "ys": [s["y"] for s in ds["ends"][id(e)]],
                     "ends": ds["ends"][id(e)]})
    keyfns = {"check": lambda s: s["check"], "visible": lambda s: str(s["visible"]),
              "submitted": lambda s: s["submitted"],
              "check+visible+submitted": lambda s: (s["check"], str(s["visible"]), s["submitted"])}
    est = {"pomdp": [r["pomdp"] for r in rows]}
    base_rate = []
    for r in rows:
        others = [y for o in rows if o["task"] != r["task"] for y in o["ys"]]
        base_rate.append(mean(others))
    for nm, kf in keyfns.items():
        preds = []
        for r, br in zip(rows, base_rate):
            same = [y for o in rows if o["task"] != r["task"] and kf(o["sig"]) == kf(r["sig"]) for y in o["ys"]]
            preds.append((sum(same) + progress.BETA * br) / (len(same) + progress.BETA))
        est[nm] = preds
    ys = [y for r in rows for y in r["ys"]]
    rep = lambda v: [x for x, r in zip(v, rows) for _ in r["ys"]]
    out = {"estimators": {nm: calib(rep(v), ys, rep(base_rate)) for nm, v in est.items()},
           "share_below_tau": {f"{c:g}": {nm: mean(p < c / (1 + c) for p in v) for nm, v in est.items()} for c in CS},
           "base_rate": mean(ys), "last_points": len(rows)}
    # Added after the plan (labelled in the report): AUC of each raw signal with its direction fixed in
    # advance (ok = higher pass chance), no fitting. Leave-one-out cell rates are biased below 0.5 for
    # weak categorical signals (dropping a task moves its own cell's mean against its label).
    raw = {"check passed": lambda s: float(s["check"] == "passed"), "visible ok": lambda s: float(visible_ok(s["visible"])),
           "submitted": lambda s: float(s["submitted"]),
           "sum of the three": lambda s: float(s["check"] == "passed") + float(visible_ok(s["visible"])) + float(s["submitted"])}
    out["raw_auc"] = {nm: auc(rep([f(r["sig"]) for r in rows]), ys) for nm, f in raw.items()}
    end = {}
    for nm in ("check", "visible", "submitted"):
        ok = [1.0 if (s["check"] == "passed" if nm == "check" else visible_ok(s["visible"]) if nm == "visible"
                      else s["submitted"]) else 0.0 for r in rows for s in r["ends"]]
        yy = [s["y"] for r in rows for s in r["ends"]]
        n_ok = sum(ok)
        end[nm] = {"auc": auc(ok, yy), "share_ok": mean(ok),
                   "pass_if_ok": mean(y for o, y in zip(ok, yy) if o) if n_ok else None,
                   "pass_if_not_ok": mean(y for o, y in zip(ok, yy) if not o) if n_ok < len(ok) else None}
    out["end_of_run"] = end
    out["pomdp_point_predictions"] = [{"task": r["task"], "p": r["pomdp"], "ys": r["ys"]} for r in rows]
    return out


def analyse(ds: dict, train: dict | None = None) -> dict:
    eps = ds["episodes"]
    fx = fixed_policies(ds)
    fits = pomdp_fits(ds, train)
    ps = {e.task_id: plans(e, ds["actions"]) for e in eps}
    out = {"name": ds["name"], "glob": ds["glob"], "tasks": len(eps), "actions": list(ds["actions"]),
           "fitted_on": train["name"] if train else "leave-one-task-out", "grid": {}}
    for c in CS:
        for lam in LAMBDAS:
            g = {"policies": {}}
            R = {}
            for fam in ("baselines", "rules"):
                for nm, pt in fx[fam].items():
                    R[nm] = reward(pt, c, lam)
                    g["policies"][nm] = {"family": fam, **summarize(pt), "reward": mean(R[nm].values())}
            for method in ("exact", "qmdp"):
                pt, ch = play_pomdp(ds, fits, c, lam, method)
                nm = f"pomdp+flag-{method}"
                R[nm] = reward(pt, c, lam)
                g["policies"][nm] = {"family": "pomdp", **summarize(pt), "reward": mean(R[nm].values()), "choices": ch}
            ois = {t: oracle_in_sample(ps[t], c, lam) for t in ps}
            R["oracle-in-sample"] = {t: v for t, (v, _) in ois.items()}
            R["oracle-cross-fit"] = {t: oracle_cross_fit(ps[t], c, lam) for t in ps}
            for nm in ("oracle-in-sample", "oracle-cross-fit"):
                g["policies"][nm] = {"family": "oracle", "reward": mean(R[nm].values())}
            g["policies"]["oracle-in-sample"]["choices"] = dict(Counter(
                ("flag@" if n.startswith(FLAG) else n.split("@")[0] + "@") +
                ("last" if n.split("@", 1)[1] == next(e for e in eps if e.task_id == t).checkpoints[-1]["label"] else "first")
                for t, (_, n) in ois.items()))
            best = max(fx["baselines"], key=lambda n: mean(R[n].values()))   # dict order: first wins ties
            g["best_baseline"] = best
            g["vs_best_baseline"] = {nm: single(sub(R[nm], R[best])) for nm in R if nm not in fx["baselines"]}
            g["vs_always_continue"] = {nm: single(sub(R[nm], R["always-continue"])) for nm in R
                                       if nm in fx["rules"]}
            g["per_task_reward"] = R
            out["grid"][key(c, lam)] = g
    out["calibration"] = calibration(ds, fits)
    return out


def pooled_comparisons(res: dict, names: tuple, ref: str, policies: list) -> dict:
    """For every grid point and policy: pooled (equal weight per dataset) difference vs ref."""
    out = {}
    for k in res[names[0]]["grid"]:
        out[k] = {}
        for nm in policies:
            diffs = {}
            for d in names:
                g = res[d]["grid"][k]
                r = g["per_task_reward"]
                b = r[g["best_baseline"]] if ref == "best" else r[ref]
                diffs[d] = sub(r[nm], b)
            out[k][nm] = pooled(diffs, names)
    return out


def tally(res: dict) -> dict:
    """Count 95% intervals entirely above / below 0 per pre-registered family."""
    fam = defaultdict(lambda: {"n": 0, "above": 0, "below": 0, "items_above": [], "items_below": []})

    def add(f, label, x):
        lo, hi = x["ci"]
        fam[f]["n"] += 1
        if lo > 1e-12:
            fam[f]["above"] += 1
            fam[f]["items_above"].append(label)
        elif hi < -1e-12:
            fam[f]["below"] += 1
            fam[f]["items_below"].append(label)

    P = key(*PRIMARY)
    add("primary", f"pomdp+flag-exact pooled dev {P}", res["pooled_dev"][P]["pomdp+flag-exact"])
    add("confirmation (C1, C2)", f"C1 pomdp+flag-exact pooled held-out {P}", res["pooled_heldout"][P]["pomdp+flag-exact"])
    add("confirmation (C1, C2)", f"C2 {res['selected_rule']} pooled held-out {P}", res["pooled_heldout"][P][res["selected_rule"]])
    rules = [n for n in res["nov25-dev"]["grid"][P]["vs_always_continue"]]
    for k in res["pooled_dev"]:
        for m in ("pomdp+flag-exact", "pomdp+flag-qmdp"):
            for d in DEV:
                add("S1 pomdp+flag vs best baseline (dev)", f"{m} {d} {k}", res[d]["grid"][k]["vs_best_baseline"][m])
            if not (k == P and m == "pomdp+flag-exact"):
                add("S1 pomdp+flag vs best baseline (dev)", f"{m} pooled {k}", res["pooled_dev"][k][m])
        for nm in rules:
            for d in DEV:
                add("S2 rules vs best baseline (dev)", f"{nm} {d} {k}", res[d]["grid"][k]["vs_best_baseline"][nm])
            add("S2 rules vs best baseline (dev)", f"{nm} pooled {k}", res["pooled_dev"][k][nm])
        for d in DEV + HELDOUT:
            for o in ("oracle-in-sample", "oracle-cross-fit"):
                add("S4 oracle room vs best baseline (bounds)", f"{o} {d} {k}", res[d]["grid"][k]["vs_best_baseline"][o])
        for nm in ("pomdp+flag-exact", res["selected_rule"]):
            if k != P:
                add("S5 C1/C2 at other (c, lambda), held-out pooled", f"{nm} pooled {k}", res["pooled_heldout"][k][nm])
            for d in HELDOUT:
                add("S5 C1/C2 at other (c, lambda), held-out pooled", f"{nm} {d} {k}", res[d]["grid"][k]["vs_best_baseline"][nm])
    for nm in rules:
        for d in DEV:
            add("S3 rules vs always-continue, c=1 lam=0 (dev)", f"{nm} {d}", res[d]["grid"][P]["vs_always_continue"][nm])
        add("S3 rules vs always-continue, c=1 lam=0 (dev)", f"{nm} pooled", res["pooled_dev_vs_ac"][P][nm])
    return dict(fam)


def run(heldout: bool = True) -> dict:
    """heldout=False: dev only (for development; the held-out sets are evaluated once, at the end)."""
    data = {n: load(n) for n in (DEV + HELDOUT if heldout else DEV)}
    assert sorted(e.task_id for e in data["swepro-hard"]["episodes"]) == \
        sorted(e.task_id for e in data["swepro-hard2"]["episodes"])
    res = {n: analyse(data[n]) for n in DEV}
    rules = list(RULES) + list(GATES)
    pols = ["pomdp+flag-exact", "pomdp+flag-qmdp", "always-flag"] + rules + ["oracle-in-sample", "oracle-cross-fit"]
    res["pooled_dev"] = pooled_comparisons(res, DEV, "best", pols)
    res["pooled_dev_vs_ac"] = pooled_comparisons(res, DEV, "always-continue", ["always-flag"] + rules)
    P = key(*PRIMARY)
    # C2 selection on dev only (pre-registered): best pooled dev reward at c=1, lambda=0; ties: list order
    dev_reward = {nm: mean(res[d]["grid"][P]["policies"][nm]["reward"] for d in DEV) for nm in rules}
    res["selected_rule"] = max(rules, key=lambda nm: dev_reward[nm])
    res["selection_dev_rewards"] = dev_reward
    if not heldout:
        return res
    # held-out: run once, frozen (POMDP fitted on the dev set named in FIT_ON)
    for n in HELDOUT:
        res[n] = analyse(data[n], train=data[FIT_ON[n]])
    res["pooled_heldout"] = pooled_comparisons(res, HELDOUT, "best", pols)
    res["tally"] = tally(res)
    res["exploratory"] = exploratory(res, data)
    return res


# --- exploratory (not pre-registered) -------------------------------------------------------------------

def exploratory(res: dict, data: dict) -> dict:
    """Re-derive the Nov 30 scratch analysis's headline quantities: cross-fit oracle room over the best
    of {always-continue, always-flag, R1, R2} at c=1, lambda=0 (its 'best rule' reference)."""
    P = key(*PRIMARY)
    out = {}
    for d in DEV:
        r = res[d]["grid"][P]["per_task_reward"]
        refs = ["always-continue", "always-flag", "R1 flag-unless-check-passed", "R2 flag-unless-visible-ok"]
        b = max(refs, key=lambda n: mean(r[n].values()))
        out[d] = {"reference": b, "oracle_cf_minus_ref": single(sub(r["oracle-cross-fit"], r[b])),
                  "R1_reward": mean(r["R1 flag-unless-check-passed"].values()),
                  "always_continue_reward": mean(r["always-continue"].values())}
    # Added after the held-out results were seen (post hoc, labelled so in the report):
    # 1. base rate vs threshold: always-continue's success S against tau = c/(1+c);
    #    at lambda = 0, always-flag beats always-continue iff S < tau.
    out["base_rate"] = {d: res[d]["grid"][key(0, 0)]["policies"]["always-continue"]["success_fixed"]
                        for d in DEV + HELDOUT if d in res}
    if all(d in res for d in HELDOUT):
        # 2. held-out, c = 1, lambda = 0: every flag policy vs always-continue (not the in-sample best baseline)
        g0 = res[HELDOUT[0]]["grid"][P]["policies"]
        names = [n for n, p in g0.items() if p["family"] in ("rules", "pomdp")]
        hv = {}
        for nm in names:
            diffs = {d: sub(res[d]["grid"][P]["per_task_reward"][nm], res[d]["grid"][P]["per_task_reward"]["always-continue"])
                     for d in HELDOUT}
            hv[nm] = {"pooled": pooled(diffs, HELDOUT), **{d: single(diffs[d]) for d in HELDOUT}}
        out["heldout_vs_always_continue"] = hv
        # 3. held-out signal quality (POMDP fitted on dev)
        out["heldout_signals"] = {d: {"base_rate": res[d]["calibration"]["base_rate"], "raw_auc": res[d]["calibration"]["raw_auc"],
                                      "end_auc": {k: v["auc"] for k, v in res[d]["calibration"]["end_of_run"].items()}}
                                  for d in HELDOUT}
    return out


# --- report ---------------------------------------------------------------------------------------------------

def f3(x) -> str:
    return "–" if x is None or x != x else f"{x:+.3f}" if isinstance(x, float) and x < 0 else f"{x:.3f}"


def fci(x: dict) -> str:
    return f"{x['diff']:+.3f} [{x['ci'][0]:+.3f}, {x['ci'][1]:+.3f}]"


def verdict(x: dict) -> str:
    if x["ci"][0] > 1e-12:
        return "confirmed"
    return "directionally consistent, not confirmed" if x["diff"] > 1e-12 else "not confirmed"


def write(res: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=1, default=str))
    P = key(*PRIMARY)
    prim = res["pooled_dev"][P]["pomdp+flag-exact"]
    c1 = res["pooled_heldout"][P]["pomdp+flag-exact"]
    sel = res["selected_rule"]
    c2 = res["pooled_heldout"][P][sel]
    L = ["# False acceptance with a flag action", "",
         "AI-generated (Claude). Offline, no model calls. Generated by `python -m policies.false_acceptance` "
         "from committed run data. Implements the pre-registration `docs/FALSE_ACCEPTANCE_PLAN.md` (committed before "
         "these numbers were computed); anything not in it is in the **Exploratory** section at the end.", "",
         "Reward per episode: **R = S − c·FA − λ·cost**. Accepting a final state: S = held-out success (mean over "
         "repeats), FA = 1 − S. **flag** (hand to a human): S = FA = 0, cost = spend so far, no rollout. "
         "Columns: S success, FA false acceptance (accepted and fails held-out), F flag rate (S + FA + F = 1), "
         "FA(vis) the narrower `evaluate.py` metric (visible pass and held-out fail). Intervals: paired task "
         "bootstrap, 95%, 2,000 draws, seed 238. Pooled = equal weight per dataset; the two SWE-bench Pro dev sets "
         "(same 24 tasks) are resampled together.", "",
         "**The hypothesis came from a post-hoc look at SWE-bench Pro 4k** (see the plan). Dev results re-derive it; "
         "only the held-out rows can confirm it.", ""]
    ocf = res["pooled_dev"][P]["oracle-cross-fit"]
    S_ac = {d: res[d]["grid"][key(0, 0)]["policies"]["always-continue"]["success_fixed"] for d in DEV}
    raw = [v for d in DEV for v in res[d]["calibration"]["raw_auc"].values() if v is not None]
    t = res["tally"]
    pol_fams = [f for f in t if not f.startswith("S4")]
    L += ["## Bottom line", "",
          f"- **Primary (dev, pre-registered): not positive.** POMDP+flag − best baseline at c = 1, λ = 0, pooled: {fci(prim)}.",
          f"- **Held-out confirmation: not confirmed.** C1 (POMDP+flag) {fci(c1)}; C2 ({sel}, chosen on dev) {fci(c2)}.",
          f"- **The room is real only in hindsight.** Cross-fit oracle − best baseline at c = 1, λ = 0, pooled dev: {fci(ocf)}. "
          "Knowing which runs fail is worth a lot once wrong fixes are penalized; the run-time signals don't know it.",
          f"- **Why:** flag is optimal iff P(pass | observations) < τ = (c + λκ)/(1 + c) (1/2 at c = 1, λ = 0). Dev base rates "
          f"are {', '.join(f'{S_ac[d]:.2f}' for d in DEV)}, above 1/2, so a flag needs a signal that isolates runs with "
          f"P < 1/2. The last-point signals' raw AUCs are {min(raw):.2f}–{max(raw):.2f}. The POMDP's leave-one-out P̂ "
          "(AUC; Brier vs base-rate Brier; share of last points with P̂ < 1/2): " + "; ".join(
              f"{d} {f3(res[d]['calibration']['estimators']['pomdp']['auc'])}, {res[d]['calibration']['estimators']['pomdp']['brier']:.3f} vs "
              f"{res[d]['calibration']['estimators']['pomdp']['brier_base_rate']:.3f}, {res[d]['calibration']['share_below_tau']['1']['pomdp']:.2f}"
              for d in DEV) + ". Whether flagging pays is set mostly by the dataset's base rate against τ, not by within-run signals.",
          f"- **Tally (policy comparisons):** " + "; ".join(f"{f}: {t[f]['above']} of {t[f]['n']} above 0, {t[f]['below']} below"
                                                          for f in pol_fams) + ".", "",
          "## Primary comparison (pre-registered)", "",
         f"Progress-POMDP+flag (exact, leave-one-task-out) minus the best baseline, c = 1, λ = 0, pooled over the "
         f"three dev sets: **{fci(prim)}**. Positive on dev: **{'yes' if prim['ci'][0] > 1e-12 else 'no'}**.", ""]
    L += ["| Dev set | Best baseline | its R | POMDP+flag exact R | diff [95%] |", "|---|---|---:|---:|---:|"]
    for d in DEV:
        g = res[d]["grid"][P]
        L.append(f"| {d} | {g['best_baseline']} | {g['policies'][g['best_baseline']]['reward']:.3f} | "
                 f"{g['policies']['pomdp+flag-exact']['reward']:.3f} | {fci(g['vs_best_baseline']['pomdp+flag-exact'])} |")
    L += ["", "## Confirmation on the held-out sets (run once, policies frozen on dev)", "",
          f"C2 rule selected on dev (best pooled dev reward at c = 1, λ = 0): **{sel}** "
          f"(dev rewards: " + "; ".join(f"{n} {v:.3f}" for n, v in res["selection_dev_rewards"].items()) + ").", "",
          f"- **C1** POMDP+flag exact (fitted on nov25-dev / swepro-hard2) vs best baseline, pooled held-out: "
          f"**{fci(c1)}** → {verdict(c1)}.",
          f"- **C2** {sel} vs best baseline, pooled held-out: **{fci(c2)}** → {verdict(c2)}.", "",
          "| Held-out set | Tasks | Best baseline | its R | POMDP+flag R | diff | " + sel + " R | diff |",
          "|---|---:|---|---:|---:|---:|---:|---:|"]
    for d in HELDOUT:
        g = res[d]["grid"][P]
        L.append(f"| {d} | {res[d]['tasks']} | {g['best_baseline']} | {g['policies'][g['best_baseline']]['reward']:.3f} | "
                 f"{g['policies']['pomdp+flag-exact']['reward']:.3f} | {fci(g['vs_best_baseline']['pomdp+flag-exact'])} | "
                 f"{g['policies'][sel]['reward']:.3f} | {fci(g['vs_best_baseline'][sel])} |")

    # threshold story
    L += ["", "## Mechanism: when is flagging optimal?", "",
          "At a terminal choice with P = P(held-out pass | observations), accepting via an action whose extra "
          "expected cost is κ beats flag iff (1 + c)·P − c − λκ > 0. So **flag is optimal iff P < τ = (c + λκ)/(1 + c)**. "
          "For accepting the current state (stop, κ = 0): τ = c/(1 + c).", "",
          "| c | 0 | 0.5 | 1 | 2 | 4 |", "|---|---:|---:|---:|---:|---:|",
          "| τ (stop, κ = 0) | " + " | ".join(f"{c / (1 + c):.3f}" for c in CS) + " |"]
    for d in DEV:
        kap = res[d]["grid"][key(0, 0)]["policies"]["always-continue"]["cost_usd"]
        L.append(f"| τ at λ = 10, κ = {d} always-continue cost ${kap:.4f} (upper end) | "
                 + " | ".join(f"{(c + 10 * kap) / (1 + c):.3f}" for c in CS) + " |")
    L += ["", "κ above is the whole always-continue spend, an upper bound on the last segment's extra cost; the "
          "base prefix is sunk and cancels between accept and flag.", "",
          "### Can run-time signals estimate P at the last decision point? (leave-one-task-out, dev)", "",
          "Target: held-out success of continue@last, scored per repeat. AUC: 0.5 = chance. Brier vs the leave-one-out "
          "base rate's Brier (lower is better).", "",
          "| Dev set | base rate | estimator | AUC | Brier | Brier (base rate) | share of last points with P̂ < 1/2 |",
          "|---|---:|---|---:|---:|---:|---:|"]
    for d in DEV:
        cal = res[d]["calibration"]
        for nm, e in cal["estimators"].items():
            L.append(f"| {d} | {cal['base_rate']:.3f} | {nm} | {f3(e['auc'])} | {e['brier']:.3f} | "
                     f"{e['brier_base_rate']:.3f} | {cal['share_below_tau']['1'][nm]:.2f} |")
    L += ["", "*Added after the plan (diagnostic):* leave-one-task-out cell rates are biased **below** 0.5 AUC for weak "
          "categorical signals (dropping a task moves its own cell's mean against its label), so a low LOO AUC above "
          "does not mean a signal points the wrong way. The raw signals, scored with the direction fixed in advance "
          "(ok → more likely to pass) and no fitting:", "",
          "| Dev set | " + " | ".join(res[DEV[0]]["calibration"]["raw_auc"]) + " |", "|---|" + "---:|" * 4]
    for d in DEV:
        L.append(f"| {d} | " + " | ".join(f3(v) for v in res[d]["calibration"]["raw_auc"].values()) + " |")
    L += ["", "Reliability of the POMDP's P̂ (dev sets pooled; repeats):", "",
          "| bin | n | mean P̂ | observed pass |", "|---|---:|---:|---:|"]
    preds = [(p["p"], y) for d in DEV for p in res[d]["calibration"]["pomdp_point_predictions"] for y in p["ys"]]
    for b in calib([p for p, _ in preds], [y for _, y in preds], [0.0] * len(preds))["reliability"]:
        L.append(f"| {b['bin']} | {b['n']} | {b['mean_pred']:.2f} | {b['mean_pass']:.2f} |")
    L += ["", "End-of-run signals of always-continue's final state (G1–G3), per repeat:", "",
          "| Dev set | signal | AUC | share ok | P(pass \\| ok) | P(pass \\| not ok) |", "|---|---|---:|---:|---:|---:|"]
    for d in DEV:
        for nm, e in res[d]["calibration"]["end_of_run"].items():
            L.append(f"| {d} | {nm} | {f3(e['auc'])} | {e['share_ok']:.2f} | {f3(e['pass_if_ok'])} | {f3(e['pass_if_not_ok'])} |")

    # tally
    L += ["", "## Multiple-comparisons tally (every pre-registered comparison)", "",
          "Intervals entirely above / below 0. With no true effect, ≈2.5% per side by chance; intervals across the "
          "grid are strongly correlated, so treat this as a rough guide.", "",
          "| Family | comparisons | above 0 | below 0 |", "|---|---:|---:|---:|"]
    for f, t in res["tally"].items():
        L.append(f"| {f} | {t['n']} | {t['above']} | {t['below']} |")
    for f, t in res["tally"].items():
        if t["items_above"] and not f.startswith("S4"):
            L += ["", f"Above 0 in *{f}*: " + "; ".join(t["items_above"])]
    s4 = next(t for f, t in res["tally"].items() if f.startswith("S4"))
    L += ["", "S4 (oracle bounds) above 0, by dataset: " + "; ".join(
        f"{d} {sum(i.split()[1] == d for i in s4['items_above'])}" for d in DEV + HELDOUT) + " (of 20 each). Full list in results.json."]

    # full grid
    L += ["", "## Full grid (pre-registered secondary comparisons S1–S5)", ""]
    for d in DEV + HELDOUT:
        L += [f"### {d} ({res[d]['tasks']} tasks; POMDP {res[d]['fitted_on']})", ""]
        for c in CS:
            for lam in LAMBDAS:
                k = key(c, lam)
                g = res[d]["grid"][k]
                L += [f"**c = {c:g}, λ = {lam:g}** (best baseline: {g['best_baseline']})", "",
                      "| Policy | R | S | FA | F | FA(vis) | cost $ | diff vs best baseline [95%] |",
                      "|---|---:|---:|---:|---:|---:|---:|---:|"]
                show = ["always-continue", "accept-submit", "stop-on-submit-and-visible-pass"]
                if g["best_baseline"] not in show:
                    show.append(g["best_baseline"])
                show += ["always-flag"] + list(RULES) + list(GATES) + ["pomdp+flag-exact", "pomdp+flag-qmdp",
                                                                       "oracle-cross-fit", "oracle-in-sample"]
                for nm in show:
                    p = g["policies"][nm]
                    diff = fci(g["vs_best_baseline"][nm]) if nm in g["vs_best_baseline"] else ""
                    if p["family"] == "oracle":
                        L.append(f"| {nm} | {p['reward']:.3f} | | | | | | {diff} |")
                    else:
                        L.append(f"| {nm} | {p['reward']:.3f} | {p['success_fixed']:.3f} | {p['fa']:.3f} | {p['flagged']:.3f} | "
                                 f"{f3(p['fa_visible'])} | {p['cost_usd']:.4f} | {diff} |")
                L += ["", "POMDP+flag exact choices: " + ", ".join(f"{a} {n}" for a, n in sorted(g["policies"]["pomdp+flag-exact"]["choices"].items()))
                      + ". In-sample oracle choices: " + ", ".join(f"{a} {n}" for a, n in sorted(g["policies"]["oracle-in-sample"]["choices"].items())), ""]
    L += ["### Pooled dev (equal weight per set), vs best baseline", "",
          "| (c, λ) | " + " | ".join(["pomdp+flag-exact", "pomdp+flag-qmdp", "always-flag", sel, "oracle-cross-fit"]) + " |",
          "|---|" + "---:|" * 5]
    for k, row in res["pooled_dev"].items():
        L.append(f"| {k} | " + " | ".join(fci(row[n]) for n in ["pomdp+flag-exact", "pomdp+flag-qmdp", "always-flag", sel, "oracle-cross-fit"]) + " |")
    L += ["", "### Pooled held-out (equal weight per set), vs best baseline", "",
          "| (c, λ) | " + " | ".join(["pomdp+flag-exact", sel, "always-flag", "oracle-cross-fit"]) + " |", "|---|" + "---:|" * 4]
    for k, row in res["pooled_heldout"].items():
        L.append(f"| {k} | " + " | ".join(fci(row[n]) for n in ["pomdp+flag-exact", sel, "always-flag", "oracle-cross-fit"]) + " |")
    L += ["", f"### S3: rules vs always-continue at c = 1, λ = 0 (dev)", "", "| Rule | " + " | ".join(DEV) + " | pooled |",
          "|---|" + "---:|" * 4]
    for nm in res["nov25-dev"]["grid"][P]["vs_always_continue"]:
        L.append(f"| {nm} | " + " | ".join(fci(res[d]["grid"][P]["vs_always_continue"][nm]) for d in DEV)
                 + f" | {fci(res['pooled_dev_vs_ac'][P][nm])} |")

    # exploratory
    L += ["", "## Exploratory (not pre-registered)", "",
          "Re-derivation of the Nov 30 scratch analysis's headline numbers, with its reference (best of always-continue, "
          "always-flag, R1, R2), at c = 1, λ = 0:", "",
          "| Dev set | reference | cross-fit oracle − reference | R1 reward | always-continue reward |", "|---|---|---:|---:|---:|"]
    ex = res["exploratory"]
    for d in DEV:
        e = ex[d]
        L.append(f"| {d} | {e['reference']} | {fci(e['oracle_cf_minus_ref'])} | {e['R1_reward']:.3f} | {e['always_continue_reward']:.3f} |")
    L += ["", "All three of the exploration's oracle rooms and R1's Pro 4k reward reproduce. Its reference equals the "
          "pre-registered best baseline (always-continue) except on Pro 4k, where R1 is the stronger reference; the "
          "pre-registered comparison against the best baseline gives larger rooms there (S4 table above).", "",
          "**Post hoc (added after the held-out results were seen).** Base rate vs threshold: at λ = 0, always-flag "
          "beats always-continue iff always-continue's success S < τ = c/(1 + c).", "",
          "| Dataset | S (always-continue) | " + " | ".join(f"S < τ at c = {c:g}?" for c in CS[1:]) + " |",
          "|---|---:|" + "---:|" * (len(CS) - 1)]
    for d, s in ex["base_rate"].items():
        L.append(f"| {d} | {s:.3f} | " + " | ".join("yes" if s < c / (1 + c) else "no" for c in CS[1:]) + " |")
    if "heldout_vs_always_continue" in ex:
        L += ["", "**Post hoc.** Held-out, c = 1, λ = 0, each flag policy vs **always-continue** (the confirmation tests used the "
              "in-sample best baseline, which on nov25-heldout is fixed-restart_full):", "",
              "| Policy | pooled | nov25-heldout (9) | swepro-heldout (5) |", "|---|---:|---:|---:|"]
        for nm, v in ex["heldout_vs_always_continue"].items():
            L.append(f"| {nm} | {fci(v['pooled'])} | {fci(v['nov25-heldout'])} | {fci(v['swepro-heldout'])} |")
        L += ["", "**Post hoc.** Held-out signal quality (raw AUC, direction fixed in advance; end-of-run AUC for G1–G3):", "",
              "| Held-out set | base rate | check passed | visible ok | submitted | sum | end check | end visible | end submitted |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for d, v in ex["heldout_signals"].items():
            L.append(f"| {d} | {v['base_rate']:.3f} | " + " | ".join(f3(x) for x in v["raw_auc"].values()) + " | "
                     + " | ".join(f3(x) for x in v["end_auc"].values()) + " |")
        L += ["", "These held-out patterns (the agent's own test command looks most informative; R1/R4/G1 beat "
              "always-continue on nov25-heldout) were **not** what the pre-registered dev selection picked (G3), "
              "rest on 9 + 5 tasks, and were seen after the fact. They are a hypothesis for new data, not a result."]
    (out / "REPORT.md").write_text("\n".join(L) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    res = run()
    write(res, args.out)
    P = key(*PRIMARY)
    print("primary (pooled dev):", fci(res["pooled_dev"][P]["pomdp+flag-exact"]))
    print("C1 (pooled held-out):", fci(res["pooled_heldout"][P]["pomdp+flag-exact"]))
    print(f"C2 {res['selected_rule']} (pooled held-out):", fci(res["pooled_heldout"][P][res["selected_rule"]]))
    print(f"wrote {args.out}/REPORT.md")


if __name__ == "__main__":
    main()
