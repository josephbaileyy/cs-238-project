"""Progress-state POMDP (Nov 29). Offline, no model calls. AI-assisted (Claude).

A second formulation next to policies/pomdp.py, which it does not change.

- Hidden state: how far the code is, measured by the held-out tests on the files at a
  decision point (the "stop" outcome) and at the end of each branch:
    done     every required test passes
    broken   a test that must keep passing fails
    partial  some new tests pass, nothing broken
    none     no new test passes
- Observation, read from the trajectory (no visible tests):
    momentum  editing / idle / looping over the last WINDOW steps
    check     passed / failed / none: the agent's last test or build command
    submitted
  Each signal is modelled separately given the state (naive Bayes).
- Transitions under continue (first -> next decision point) are counted from the base
  trajectory. P(done at the end | state, action) is counted from the branch outcomes;
  stop succeeds exactly when the state is done.
- Thresholds were fixed before looking at results: WINDOW = 10 steps, looping = the same
  command or the same failing output at least LOOP_N = 3 times in the window.

    python -m policies.progress --runs 'runs/swepro-hard/*' --supplements '' --out results/progress/swepro-hard
"""

from __future__ import annotations

import argparse
import glob
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from . import pomdp
from .baselines import Policy, baselines
from .evaluate import METRICS, Episode, _rows, evaluate, rollout, supplements_for
from .pomdp import EXTRA_ACTIONS, PREFERENCE, bootstrap, is_last, load_episodes, oracle, paired_bootstrap

STATES = ("done", "partial", "none", "broken")
FEATURES = {"momentum": ("editing", "idle", "looping"), "check": ("passed", "failed", "none"),
            "submitted": (False, True), "visible": (False, True, "no_tests")}
MAIN = ("momentum", "check", "submitted")
ABLATIONS = {"none": (), "momentum": ("momentum",), "check": ("check",), "submitted": ("submitted",),
             "momentum+check+submitted": MAIN, "main+visible": MAIN + ("visible",)}
WINDOW, LOOP_N = 10, 3
ALPHA, BETA = 0.5, 2.0     # smoothing: counts, and shrinkage of success rates

CHECK_CMD = re.compile(r"\b(pytest|py\.test|unittest|tox|go (test|build|vet)|cargo (test|build|check)|"
                       r"(npm|yarn|pnpm)( run)? (test|build|lint|typecheck)|npx (jest|vitest|mocha|tsc)|"
                       r"jest|vitest|mocha|tsc|make (test|check|build))\b")
# A pipe hides the exit code (`pytest ... | tail`), so these markers also count as a failure.
FAIL_OUT = re.compile(r"(^|\n)(FAIL|--- FAIL|FAILED|ERROR)\b|[1-9]\d* (failed|errors?)\b|Traceback \(most recent|"
                      r"\bpanic:|error TS\d+|\berror\[E\d+\]|cannot find (module|package)|\bundefined: ")


# --- state -----------------------------------------------------------------------

def state_of(h: dict) -> str:
    """State from a held-out grading result (SWE-bench Pro or the SWE-rebench format)."""
    if h.get("all_passed_fixed"):
        return "done"
    f2p, p2p = h.get("fail_to_pass") or {}, h.get("pass_to_pass") or {}
    if "counts" in f2p:      # SWE-rebench runs
        passed, broken = f2p["counts"].get("passed", 0), p2p.get("all_passed") is False
    else:                    # SWE-bench Pro runs
        passed, broken = f2p.get("passed", 0), p2p.get("passed", 0) < p2p.get("total", 0)
    return "broken" if broken else "partial" if passed > 0 else "none"


# --- observation -------------------------------------------------------------------

def _steps(messages: list) -> list[tuple[str, int, str]]:
    """(command, return code, output) for every command the agent ran, in order."""
    calls, out = {}, []
    for m in messages:
        if m.get("role") == "assistant":
            for tc in m.get("tool_calls") or []:
                try:
                    calls[tc["id"]] = json.loads(tc["function"]["arguments"]).get("command", "")
                except (KeyError, ValueError, TypeError):
                    calls[tc.get("id")] = ""
        elif m.get("role") == "tool":
            try:
                r = json.loads(m.get("content") or "{}")
                rc, text = r.get("returncode", 0), str(r.get("output", ""))
            except ValueError:
                rc, text = 0, str(m.get("content"))
            out.append((calls.get(m.get("tool_call_id"), ""), rc if isinstance(rc, int) else 1, text))
    return out


def _turns(messages: list) -> int:
    return sum(m.get("role") == "assistant" for m in messages)


def signals(ep: Episode, base_commit: str | None) -> dict:
    """label -> {"momentum", "check", "submitted", "visible"} at each decision point."""
    out, prev_commit, prev_turns = {}, base_commit, 0
    for cp in ep.checkpoints:
        msgs = cp.get("messages") or []
        # commands since the previous decision point, at most the last WINDOW agent turns
        turns, start, seen = _turns(msgs), 0, 0
        skip = max(prev_turns, turns - WINDOW)
        for j, m in enumerate(msgs):
            if m.get("role") == "assistant":
                if seen == skip:
                    start = j
                    break
                seen += 1
        else:
            start = len(msgs)
        window = _steps(msgs[start:])
        cmds = Counter(re.sub(r"\s+", " ", c).strip() for c, _, _ in window if c.strip())
        errs = Counter(o.strip()[:200] for _, rc, o in window if rc != 0 and o.strip())
        looping = any(n >= LOOP_N for n in cmds.values()) or any(n >= LOOP_N for n in errs.values())
        edited = cp.get("commit") != prev_commit
        check = "none"
        for c, rc, o in window:
            if CHECK_CMD.search(c):
                check = "failed" if rc != 0 or FAIL_OUT.search(o) else "passed"
        vis = cp.get("visible") or {}
        out[cp["label"]] = {"momentum": "looping" if looping else "editing" if edited else "idle", "check": check,
                            "submitted": bool(cp.get("submitted")),
                            "visible": bool(vis.get("all_passed")) if pomdp.has_visible_tests(vis) else "no_tests"}
        prev_commit, prev_turns = cp.get("commit"), turns
    return out


# --- data ----------------------------------------------------------------------------

@dataclass
class Point:
    task_id: str
    label: str
    first: bool
    last: bool
    state: str
    next_state: str | None     # state at the next decision point of the base trajectory
    obs: dict
    success: dict              # action -> mean held-out success over repeats
    cost: dict
    segment_cost: float


def points(ep: Episode, supplements=None) -> list[Point]:
    manifest = json.loads((ep.run_dir / "manifest.json").read_text())
    base_commit = manifest.get("base_commit") or "image"     # "image": the Docker runs' untouched state
    sig = signals(ep, base_commit)
    rows = _rows(ep.run_dir)
    state = {r["decision_point"]: state_of(r["heldout"]) for r in rows if r["action"] == "stop"}
    out, old = [], pomdp.points(ep)
    for i, (cp, p) in enumerate(zip(ep.checkpoints, old)):
        lab = cp["label"]
        nxt = state.get(ep.checkpoints[i + 1]["label"]) if i + 1 < len(ep.checkpoints) else None
        out.append(Point(ep.task_id, lab, p.first, p.last, state[lab], nxt, sig[lab], p.success, p.cost, p.segment_cost))
    return out


# --- model -----------------------------------------------------------------------------

def _norm(d: dict) -> dict:
    z = sum(d.values())
    return {k: v / z for k, v in d.items()} if z > 0 else {k: 1 / len(d) for k in d}


@dataclass
class Model:
    actions: tuple
    features: tuple
    prior: dict            # s -> P(s) at the first decision point
    O: dict                # feature -> s -> {value: P(value | s)}
    T: dict                # s -> {s': P(s' at the next point | s, continue)}
    success: dict          # (s, a, first) -> P(done at the end | s, a)
    cost: dict             # (a, first) -> mean branch cost (USD)
    segment_cost: float

    def likelihood(self, s: str, o: dict) -> float:
        p = 1.0
        for f in self.features:
            p *= self.O[f][s][o[f]]
        return p

    def update(self, b: dict, o: dict) -> dict:
        return _norm({s: b[s] * self.likelihood(s, o) for s in STATES})

    def predict(self, b: dict) -> dict:
        return {s2: sum(b[s] * self.T[s][s2] for s in STATES) for s2 in STATES}

    def belief(self, seen: list) -> dict:
        b = dict(self.prior)
        for k, o in enumerate(seen):
            if k:
                b = self.predict(b)
            b = self.update(b, o)
        return b

    def obs_space(self) -> list[dict]:
        out = [{}]
        for f in self.features:
            out = [{**o, f: v} for o in out for v in FEATURES[f]]
        return out

    def exits(self, first: bool, last: bool) -> list:
        out = [a for a in self.actions if a != "continue" and not (a == "rollback" and first)]
        return (["continue"] if last else []) + out

    def exit_value(self, b: dict, a: str, first: bool, lam: float) -> float:
        return sum(b[s] * self.success[(s, a, first)] for s in STATES) - lam * self.cost[(a, first)]

    def q_values(self, b: dict, first: bool, last: bool, lam: float, method: str = "exact") -> dict:
        q = {a: self.exit_value(b, a, first, lam) for a in self.exits(first, last)}
        if not last:
            later = self.exits(False, True)
            if method == "exact":
                bp, cont = self.predict(b), 0.0
                for o in self.obs_space():
                    po = sum(bp[s] * self.likelihood(s, o) for s in STATES)
                    if po > 0:
                        b2 = self.update(bp, o)
                        cont += po * max(self.exit_value(b2, a, False, lam) for a in later)
            else:   # qmdp
                v = {s: max(self.success[(s, a, False)] - lam * self.cost[(a, False)] for a in later) for s in STATES}
                cont = sum(b[s] * sum(self.T[s][s2] * v[s2] for s2 in STATES) for s in STATES)
            q["continue"] = cont - lam * self.segment_cost
        return q


def fit(pts: list[Point], actions: tuple, features: tuple = MAIN) -> Model:
    prior = _norm({s: ALPHA + sum(p.first and p.state == s for p in pts) for s in STATES})
    O = {f: {s: _norm({v: ALPHA + sum(p.state == s and p.obs[f] == v for p in pts) for v in FEATURES[f]})
             for s in STATES} for f in features}
    T = {s: _norm({s2: ALPHA + sum(p.state == s and p.next_state == s2 for p in pts) for s2 in STATES})
         for s in STATES}
    success, cost = {}, {}
    for a in actions:
        have = [p for p in pts if a in p.success]
        overall = mean(p.success[a] for p in have) if have else 0.0
        for s in STATES:
            in_s = [p for p in have if p.state == s]
            p_s = (sum(p.success[a] for p in in_s) + BETA * overall) / (len(in_s) + BETA)
            for first in (True, False):
                sub = [p for p in in_s if p.first == first]
                success[(s, a, first)] = (sum(p.success[a] for p in sub) + BETA * p_s) / (len(sub) + BETA)
                if a == "stop":     # by construction
                    success[(s, a, first)] = 1.0 if s == "done" else 0.0
        for first in (True, False):
            c = [p.cost[a] for p in have if p.first == first] or [p.cost[a] for p in have] or [0.0]
            cost[(a, first)] = mean(c)
    segs = [p.segment_cost for p in pts if not p.last]
    return Model(actions, tuple(features), prior, O, T, success, cost, mean(segs) if segs else 0.0)


class ProgressPolicy(Policy):
    def __init__(self, model: Model, lam: float, method: str, obs_by_label: dict):
        self.model, self.lam, self.method, self.obs = model, lam, method, obs_by_label
        self.name, self._seen = f"progress-{method}", []

    def act(self, obs) -> str:
        first, last = not obs.history, is_last(obs)
        if first:
            self._seen = []
        self._seen.append(self.obs[obs.label])
        q = self.model.q_values(self.model.belief(self._seen), first, last, self.lam, self.method)
        best = max(q.values())
        return next(a for a in PREFERENCE if a in q and q[a] >= best - 1e-9)


# --- evaluation --------------------------------------------------------------------------

def _play(model: Model, eps: list[Episode], pts_of: dict, lam: float, method: str, lambdas) -> dict:
    per_task, choices, by_task = {}, Counter(), defaultdict(list)
    for ep in eps:
        policy = ProgressPolicy(model, lam, method, {p.label: p.obs for p in pts_of[id(ep)]})
        by_task[ep.task_id].append(rollout(policy, ep))
    for task, rs in by_task.items():
        per_task[task] = {m: mean(r[m] for r in rs) for m in METRICS}
        choices.update(f"{r['action']}@{r['decision_point']}" for r in rs)
    return pomdp._summarize(per_task, choices, lambdas)


def loto(eps, pts_of, actions, lam, method, lambdas, features=MAIN) -> dict:
    per_task, choices = {}, Counter()
    for task in sorted({e.task_id for e in eps}):
        train = [p for e in eps if e.task_id != task for p in pts_of[id(e)]]
        r = _play(fit(train, actions, features), [e for e in eps if e.task_id == task], pts_of, lam, method, lambdas)
        per_task.update(r["per_task"])
        choices.update(r["choices"])
    return pomdp._summarize(per_task, choices, lambdas)


def run(runs: str, supplements, lambdas, test: str | None = None) -> dict:
    dirs = [Path(p) for p in sorted(glob.glob(runs)) if ".partial-" not in p and (Path(p) / "summary.json").exists()]
    eps, actions = load_episodes(dirs, supplements)
    pts_of = {id(e): points(e) for e in eps}
    allp = [p for e in eps for p in pts_of[id(e)]]
    test_eps = eps
    if test:    # fit once on `runs`, play on `test`
        tdirs = [Path(p) for p in sorted(glob.glob(test)) if ".partial-" not in p and (Path(p) / "summary.json").exists()]
        test_eps = [Episode.load(d) for d in tdirs]
        for e in test_eps:
            pts_of[id(e)] = points(e)
    extra = [a for a in actions if a in EXTRA_ACTIONS]
    base = evaluate(baselines(extra_actions=extra), test_eps, lambdas)
    res = {"runs": runs, "test": test, "tasks": len({e.task_id for e in test_eps}), "actions": list(actions),
           "lambdas": list(lambdas), "points": len(allp),
           "state_counts": {f"{'first' if f else 'later'}": dict(Counter(p.state for p in allp if p.first == f))
                            for f in (True, False)},
           "obs_by_state": {f: {s: dict(Counter(str(p.obs[f]) for p in allp if p.state == s)) for s in STATES}
                            for f in FEATURES},
           "transitions_continue": {s: dict(Counter(p.next_state for p in allp if p.state == s and p.next_state))
                                    for s in STATES},
           "success_by_state": {s: {a: (round(mean(p.success[a] for p in allp if p.state == s and a in p.success), 3)
                                        if any(p.state == s and a in p.success for p in allp) else None)
                                    for a in actions} for s in STATES},
           # decision points behind each success_by_state cell (Nov 30, for the report figure)
           "n_by_state": {s: {a: sum(p.state == s and a in p.success for p in allp) for a in actions} for s in STATES},
           "sweep": {}}
    full = fit(allp, actions)
    for lam in lambdas:
        L, row = str(lam), {}
        best = max(base, key=lambda n: base[n]["summary"]["reward"][L])
        row["baselines"] = {n: base[n]["summary"] for n in ("always-continue", best)}
        row["best_baseline"] = best
        row["oracle"] = oracle(test_eps, lam, actions, lambdas)["summary"]
        if test:
            old_model = pomdp.fit(eps, actions)
            row["old-pomdp-exact"] = evaluate([pomdp.BeliefPolicy(old_model, lam, "exact")], test_eps, lambdas)["pomdp-exact"]
            new = {m: _play(full, test_eps, pts_of, lam, m, lambdas) for m in ("exact", "qmdp")}
            abl = {n: _play(fit(allp, actions, f), test_eps, pts_of, lam, "exact", lambdas) for n, f in ABLATIONS.items()}
        else:
            row["old-pomdp-exact"] = pomdp.loto(eps, actions, lam, "exact", lambdas)
            new = {m: loto(eps, pts_of, actions, lam, m, lambdas) for m in ("exact", "qmdp")}
            abl = {n: loto(eps, pts_of, actions, lam, "exact", lambdas, f) for n, f in ABLATIONS.items()}
        for m, r in new.items():
            r["ci"] = bootstrap(r["per_task"], lam)
            r["vs_best_baseline"] = paired_bootstrap(r["per_task"], base[best]["per_task"], lam)
            r["vs_always_continue"] = paired_bootstrap(r["per_task"], base["always-continue"]["per_task"], lam)
            row[f"progress-{m}"] = r
        row["old-pomdp-exact"] = {"summary": row["old-pomdp-exact"]["summary"], "choices": row["old-pomdp-exact"]["choices"]}
        row["ablation"] = {n: {"reward": r["summary"]["reward"][L], "success": r["summary"]["success_fixed"],
                               "choices": r["choices"]} for n, r in abl.items()}
        res["sweep"][L] = row
    return res


def write(res: dict, out: Path, title: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=1, default=str))
    mode = f"fitted on `{res['runs']}`, played on `{res['test']}`" if res["test"] else f"leave-one-task-out on `{res['runs']}`"
    L = [f"# {title}", "", f"Progress-state POMDP, {mode}. {res['tasks']} tasks, {res['points']} training decision points. "
         "Generated by `python -m policies.progress`. Numbers only. AI-generated tables (Claude). No model calls.", "",
         "## States at the training decision points", "", "| | " + " | ".join(STATES) + " |", "|---|" + "---:|" * 4]
    for k, c in res["state_counts"].items():
        L.append(f"| {k} | " + " | ".join(str(c.get(s, 0)) for s in STATES) + " |")
    for f in MAIN:
        vals = [str(v) for v in FEATURES[f]]
        L += ["", f"## Observation counts: {f} by state", "", "| state | " + " | ".join(vals) + " |", "|---|" + "---:|" * len(vals)]
        for s in STATES:
            L.append(f"| {s} | " + " | ".join(str(res["obs_by_state"][f][s].get(v, 0)) for v in vals) + " |")
    L += ["", "## Next state after continue (first -> next decision point), counts", "",
          "| from | " + " | ".join(STATES) + " |", "|---|" + "---:|" * 4]
    for s in STATES:
        L.append(f"| {s} | " + " | ".join(str(res["transitions_continue"][s].get(s2, 0)) for s2 in STATES) + " |")
    acts = res["actions"]
    L += ["", "## Held-out success by state and action (mean over decision points)", "",
          "| state | " + " | ".join(acts) + " |", "|---|" + "---:|" * len(acts)]
    for s in STATES:
        L.append(f"| {s} | " + " | ".join("-" if res["success_by_state"][s][a] is None else f"{res['success_by_state'][s][a]:.2f}"
                                           for a in acts) + " |")
    for lam in map(str, res["lambdas"]):
        row = res["sweep"][lam]
        L += ["", f"## lambda = {float(lam):g}", "", "| Policy | Reward | Success | Cost $ |", "|---|---:|---:|---:|"]
        entries = [("oracle (upper bound)", row["oracle"])]
        entries += [(n, s) for n, s in row["baselines"].items()]
        entries += [("old pomdp-exact", row["old-pomdp-exact"]["summary"]),
                    ("**progress-exact**", row["progress-exact"]["summary"]),
                    ("**progress-qmdp**", row["progress-qmdp"]["summary"])]
        seen = set()
        for n, s in sorted(entries, key=lambda x: -x[1]["reward"][lam]):
            if n not in seen:
                seen.add(n)
                L.append(f"| {n} | {s['reward'][lam]:.3f} | {s['success_fixed']:.3f} | {s['cost_usd']:.4f} |")
        pe = row["progress-exact"]
        L += ["", f"Best baseline: {row['best_baseline']}. progress-exact vs. best baseline, paired 95%: "
              f"[{pe['vs_best_baseline'][0]:+.3f}, {pe['vs_best_baseline'][1]:+.3f}]; vs. always-continue: "
              f"[{pe['vs_always_continue'][0]:+.3f}, {pe['vs_always_continue'][1]:+.3f}].",
              "progress-exact choices: " + ", ".join(f"{k} {v}" for k, v in sorted(pe["choices"].items())), "",
              "Ablation (exact): " + "; ".join(f"{n} {a['reward']:.3f}" for n, a in row["ablation"].items())]
    (out / "REPORT.md").write_text("\n".join(L) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", required=True, help="glob of run directories to fit on")
    ap.add_argument("--test", help="glob of run directories to play on (default: leave-one-task-out on --runs)")
    ap.add_argument("--supplements", default="", help="extra-arm runs for --runs ('' for none)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--title", default="Progress-state POMDP")
    # 30, 100, 300 added Nov 30: tasks cost $0.01-0.03, so cost only matters at lambda >= ~10
    ap.add_argument("--lambdas", nargs="*", type=float, default=[0.0, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0])
    args = ap.parse_args()
    res = run(args.runs, Path(args.supplements) if args.supplements else None, args.lambdas, args.test)
    write(res, args.out, args.title)
    print(f"wrote {args.out}/REPORT.md")


if __name__ == "__main__":
    main()
