"""Step-by-step stopping analysis for the STOPGRID run (docs/STOPGRID_PLAN.md). Offline, no model calls.
AI-generated (Claude), written Nov 30 BEFORE any STOPGRID data existed.

    python -m policies.stopgrid                         # runs/swepro-stopgrid -> results/stopgrid/
    python -m policies.stopgrid --runs DIR --out DIR

The run grades the base trajectory's files after every step (checkpoints 1..30, --base-only),
so each task is a sequence of steps with a held-out grade, the controller's signals and the
spend so far. A stopping policy picks one step; the task then scores that step's grade and pays
that step's spend. The agent's own submit (or the step cap) ends the sequence: the "plain agent".

Everything that decides the headline is fixed here before the data: the rule list, the delays,
the oracles, the leave-one-task-out selection, the POMDP, lambda, the bootstrap and the
thresholds. Don't change them after seeing results; add anything new under "Exploratory".
"""

from __future__ import annotations

import argparse
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import mean

from .evaluate import _ledger, _read_json, _rows, has_visible_tests
from .progress import CHECK_CMD, FAIL_OUT, _steps

REPO = Path(__file__).resolve().parents[1]
RUNS = REPO / "runs" / "swepro-stopgrid"
OUT = REPO / "results" / "stopgrid"

# --- pre-registered settings (Nov 30) ------------------------------------------------------
SIGNALS = ("visible-pass", "check-passed", "visible-pass-and-check-passed")
DELAYS = (0, 2, 5)              # fire once the signal has held at k+1 consecutive checkpoints
MAX_LOSS = -0.042               # success may drop by at most one task in 24 (bootstrap lower bound)
MIN_CAPTURE = 0.25              # share of the oracle stop's saving the rule must capture
LAM_MAIN = 10.0                 # as results/voi and results/cost_frontier
LAMBDAS = (0.0, 1.0, 3.0, 10.0, 30.0, 100.0)
N_BOOT, SEED = 2000, 238        # as the other analyses
GRID = 201                      # belief grid of the stopping POMDP
SMOOTH = 0.5                    # add-one-half smoothing for every POMDP count


# --- data -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Step:
    step: int
    solved: bool       # held-out grade of the files at this step (fixed tests): hidden from the controller
    submitted: bool    # the agent submitted at this step (ends the sequence)
    visible: str       # "pass", "fail" or "no_tests": the task's visible tests on these files
    check: str         # "passed", "failed" or "none": the agent's most recent test/build command so far
    cost: float        # base-trajectory dollars through this step


@dataclass(frozen=True)
class Task:
    task_id: str
    steps: tuple       # Steps in order; the last is where the plain agent ends


def last_check(messages: list) -> str:
    """Outcome of the agent's most recent test or build command (policies.progress's patterns)."""
    out = "none"
    for cmd, rc, text in _steps(messages):
        if CHECK_CMD.search(cmd):
            out = "failed" if rc != 0 or FAIL_OUT.search(text) else "passed"
    return out


def load_task(run_dir: Path) -> Task:
    run_dir = Path(run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    stops = {r["decision_point"]: r for r in _rows(run_dir) if r["action"] == "stop"}
    base = [e for e in _ledger(run_dir) if e["branch"] == "base"]
    by_step = {}
    for c in sorted((_read_json(p) for p in (run_dir / "checkpoints").glob("*.json*")), key=lambda c: c["step"]):
        by_step[c["step"]] = c                     # one checkpoint per step (the later file wins)
    steps = []
    for s, c in sorted(by_step.items()):
        row = stops.get(c["label"])
        if not row or "heldout" not in row:
            raise ValueError(f"{run_dir.name}: no held-out grade at {c['label']}")
        vis = c.get("visible") or {}
        steps.append(Step(step=s, solved=bool(row["heldout"]["all_passed_fixed"]), submitted=bool(c.get("submitted")),
                          visible="no_tests" if not has_visible_tests(vis) else "pass" if vis.get("all_passed") else "fail",
                          check=last_check(c.get("messages") or []),
                          cost=sum(e["cost_usd"] for e in base if e["step"] <= s)))
    if not steps:
        raise ValueError(f"{run_dir.name}: no checkpoints")
    return Task(manifest.get("task_id", run_dir.name), tuple(steps))


def load(runs: Path) -> tuple[list[Task], list[str]]:
    """Every complete run under runs/, and the names of the ones skipped."""
    tasks, skipped = [], []
    for d in sorted(p for p in Path(runs).iterdir() if (p / "manifest.json").exists()):
        summ = d / "summary.json"
        if not summ.exists() or json.loads(summ.read_text()).get("status") != "complete":
            skipped.append(d.name)
            continue
        tasks.append(load_task(d))
    return tasks, skipped


# --- stopping policies: each returns the index of the step it stops at ---------------------------

def plain(t: Task) -> int:
    return len(t.steps) - 1


def fires(signal: str, s: Step) -> bool:
    vis, chk = s.visible == "pass", s.check == "passed"
    return {"visible-pass": vis, "check-passed": chk, "visible-pass-and-check-passed": vis and chk}[signal]


def rule_stop(t: Task, signal: str, delay: int) -> int:
    run = 0
    for i, s in enumerate(t.steps):
        run = run + 1 if fires(signal, s) else 0
        if run > delay:
            return i
    return plain(t)


RULES = {f"{sig} (k={k})": (sig, k) for sig in SIGNALS for k in DELAYS}


def oracle_solved(t: Task) -> int:
    """The oracle stop: first solved step, else as the plain agent. Never loses success."""
    return next((i for i, s in enumerate(t.steps) if s.solved), plain(t))


def perfect_verifier(t: Task) -> int:
    """First solved step, else stop after step 1: what a perfect "done / never done" verifier allows."""
    return next((i for i, s in enumerate(t.steps) if s.solved), 0)


def hindsight(t: Task, lam: float) -> int:
    """Best single step for success - lam * cost; earliest on ties."""
    vals = [s.solved - lam * s.cost for s in t.steps]
    return vals.index(max(vals))


# --- leave-one-task-out rule choice --------------------------------------------------------

def choose_rule(train: list[Task]) -> str | None:
    """On the training tasks: the rule with the largest mean saving whose success is at most
    |MAX_LOSS| below the plain agent's; None (= plain agent) when no rule saves money or there are
    no training tasks (a one-task dry run)."""
    if not train:
        return None
    best, best_saving = None, 1e-12
    for name, (sig, k) in RULES.items():
        d_s = mean(t.steps[rule_stop(t, sig, k)].solved - t.steps[plain(t)].solved for t in train)
        saving = mean(t.steps[plain(t)].cost - t.steps[rule_stop(t, sig, k)].cost for t in train)
        if d_s >= MAX_LOSS and saving > best_saving:
            best, best_saving = name, saving
    return best


def loto_rule(tasks: list[Task]) -> tuple[list[int], list]:
    stops, chosen = [], []
    for i, t in enumerate(tasks):
        name = choose_rule(tasks[:i] + tasks[i + 1:])
        chosen.append(name)
        stops.append(plain(t) if name is None else rule_stop(t, *RULES[name]))
    return stops, chosen


# --- two-state stopping POMDP (done / not done), fitted leave-one-task-out -------------------

OBS = [(v, c) for v in ("pass", "fail", "no_tests") for c in ("passed", "failed", "none")]


@dataclass
class StopModel:
    b0: float           # P(done) at step 1, before its observation
    p_solve: float      # P(done next step | not done)
    p_break: float      # P(not done next step | done)
    obs: dict           # state -> {(visible, check): prob}
    sub: dict           # state -> P(agent submits at this step)
    step_cost: float    # mean dollars per step
    cap: int            # last step

    def predict(self, b: float) -> float:
        return b * (1 - self.p_break) + (1 - b) * self.p_solve

    def lik(self, done: bool, o: tuple, submitted: bool) -> float:
        p = self.sub[done]
        return self.obs[done][o] * (p if submitted else 1 - p)

    def post(self, prior: float, o: tuple, submitted: bool) -> tuple[float, float]:
        """(P(o, submitted | prior), posterior P(done))."""
        a, z = prior * self.lik(True, o, submitted), (1 - prior) * self.lik(False, o, submitted)
        return a + z, (a / (a + z) if a + z > 0 else prior)


def fit(train: list[Task]) -> StopModel:
    n = lambda k: k + SMOOTH                                   # noqa: E731
    first = [t.steps[0].solved for t in train]
    trans = [(a.solved, b.solved) for t in train for a, b in zip(t.steps, t.steps[1:])]
    obs, sub = {}, {}
    for done in (True, False):
        pts = [s for t in train for s in t.steps if s.solved == done]
        tot = len(pts) + SMOOTH * len(OBS)
        obs[done] = {o: n(sum((s.visible, s.check) == o for s in pts)) / tot for o in OBS}
        sub[done] = n(sum(s.submitted for s in pts)) / (len(pts) + 2 * SMOOTH)
    costs = [b.cost - a.cost for t in train for a, b in zip(t.steps, t.steps[1:])] or [0.0]
    return StopModel(b0=n(sum(first)) / (len(first) + 2 * SMOOTH),
                     p_solve=n(sum(not a and b for a, b in trans)) / (sum(not a for a, _ in trans) + 2 * SMOOTH),
                     p_break=n(sum(a and not b for a, b in trans)) / (sum(a for a, _ in trans) + 2 * SMOOTH),
                     obs=obs, sub=sub, step_cost=max(mean(costs), 0.0),
                     cap=max(t.steps[-1].step for t in train))


def values(m: StopModel, lam: float) -> list[list[float]]:
    """V[t][g]: value at step t (1..cap) of belief GRID point g, after that step's observation,
    when the agent has not submitted. Reward: success - lam * spend from here on."""
    grid = [g / (GRID - 1) for g in range(GRID)]
    V = [None] * (m.cap + 1)
    V[m.cap] = grid[:]
    for t in range(m.cap - 1, 0, -1):
        nxt = V[t + 1]
        V[t] = [max(b, cont(m, b, lam, nxt)) for b in grid]
    return V


def _interp(row: list[float], b: float) -> float:
    x = b * (GRID - 1)
    i = min(int(x), GRID - 2)
    return row[i] + (row[i + 1] - row[i]) * (x - i)


def cont(m: StopModel, b: float, lam: float, nxt: list[float]) -> float:
    """Value of one more step from belief b; a submit next step ends the task with its belief."""
    prior, v = m.predict(b), -lam * m.step_cost
    for o in OBS:
        for submitted in (True, False):
            p, b2 = m.post(prior, o, submitted)
            v += p * (b2 if submitted else _interp(nxt, b2))
    return v


def pomdp_stop(t: Task, m: StopModel, lam: float, V) -> int:
    b = m.b0
    for i, s in enumerate(t.steps):
        b = m.post(b if i == 0 else m.predict(b), (s.visible, s.check), s.submitted)[1]
        if i == len(t.steps) - 1:
            return i
        if s.step < m.cap and b >= cont(m, b, lam, V[s.step + 1]) - 1e-12:
            return i
    return plain(t)


def loto_pomdp(tasks: list[Task], lam: float) -> list[int]:
    out = []
    for i, t in enumerate(tasks):
        if len(tasks) < 2:                                     # one-task dry run: nothing to fit on
            out.append(plain(t))
            continue
        m = fit(tasks[:i] + tasks[i + 1:])
        m.cap = max(m.cap, t.steps[-1].step)
        out.append(pomdp_stop(t, m, lam, values(m, lam)))
    return out


# --- scoring --------------------------------------------------------------------------------

def outcome(tasks: list[Task], stops: list[int]) -> dict:
    s = [t.steps[i].solved for t, i in zip(tasks, stops)]
    c = [t.steps[i].cost for t, i in zip(tasks, stops)]
    return {"success": mean(s), "cost_usd": mean(c), "per_task": list(zip(map(int, s), c))}


def reward(o: dict, lam: float) -> float:
    return o["success"] - lam * o["cost_usd"]


def boot_ci(diffs: list[float], n: int = N_BOOT, seed: int = SEED) -> list[float]:
    """Paired task bootstrap of a mean difference: [mean, 2.5%, 97.5%]."""
    rng, k = random.Random(seed), len(diffs)
    draws = sorted(mean(rng.choice(diffs) for _ in range(k)) for _ in range(n))
    return [mean(diffs), draws[int(0.025 * n)], draws[int(0.975 * n) - 1]]


def compare(tasks, stops, base_stops, oracle_saving: float) -> dict:
    ds = [t.steps[i].solved - t.steps[j].solved for t, i, j in zip(tasks, stops, base_stops)]
    sav = mean(t.steps[j].cost - t.steps[i].cost for t, i, j in zip(tasks, stops, base_stops))
    lo = boot_ci(ds)
    capture = sav / oracle_saving if oracle_saving > 1e-12 else None
    return {"success_diff": lo, "saving_usd": sav, "capture": capture,
            "passes": lo[1] >= MAX_LOSS and capture is not None and capture >= MIN_CAPTURE}


def describe(tasks: list[Task]) -> dict:
    rows, broken = [], 0
    for t in tasks:
        f = oracle_solved(t)
        solved_ever = t.steps[f].solved
        later_broken = solved_ever and any(not s.solved for s in t.steps[f + 1:])
        broken += later_broken
        end = t.steps[-1]
        rows.append({"task": t.task_id, "first_solved_step": t.steps[f].step if solved_ever else None,
                     "end_step": end.step, "submitted": end.submitted, "solved_at_end": end.solved,
                     "steps_after_first_solved": end.step - t.steps[f].step if solved_ever else None,
                     "usd_after_first_solved": end.cost - t.steps[f].cost if solved_ever else None,
                     "usd_total": end.cost, "broken_after_solved": later_broken})
    solved = [r for r in rows if r["first_solved_step"] is not None]
    return {"tasks": rows, "n": len(rows), "n_ever_solved": len(solved),
            "n_solved_at_end": sum(r["solved_at_end"] for r in rows),
            "n_broken_after_solved": broken,
            "share_of_spend_after_first_solved": (sum(r["usd_after_first_solved"] for r in solved)
                                                  / sum(r["usd_total"] for r in solved)) if solved and sum(
                                                      r["usd_total"] for r in solved) > 0 else None}


def analyze(tasks: list[Task]) -> dict:
    if not tasks:
        raise ValueError("no complete STOPGRID runs")
    base = [plain(t) for t in tasks]
    orc = [oracle_solved(t) for t in tasks]
    ver = [perfect_verifier(t) for t in tasks]
    o_plain, o_orc, o_ver = outcome(tasks, base), outcome(tasks, orc), outcome(tasks, ver)
    oracle_saving = o_plain["cost_usd"] - o_orc["cost_usd"]
    loto, chosen = loto_rule(tasks)
    rules = {name: compare(tasks, [rule_stop(t, sig, k) for t in tasks], base, oracle_saving)
             for name, (sig, k) in RULES.items()}
    primary = compare(tasks, loto, base, oracle_saving)
    sweep, pom_by_lam = {}, {}
    for lam in LAMBDAS:
        pom = pom_by_lam[lam] = loto_pomdp(tasks, lam)
        row = {"plain agent": reward(o_plain, lam), "oracle stop (first solved)": reward(o_orc, lam),
               "perfect verifier": reward(o_ver, lam),
               "hindsight best step": reward(outcome(tasks, [hindsight(t, lam) for t in tasks]), lam),
               "rule chosen leave-one-task-out": reward(outcome(tasks, loto), lam),
               "stopping POMDP (leave-one-task-out)": reward(outcome(tasks, pom), lam)}
        row.update({f"rule {n}": reward(outcome(tasks, [rule_stop(t, s, k) for t in tasks]), lam)
                    for n, (s, k) in RULES.items()})
        sweep[str(lam)] = row
    pom_main = pom_by_lam[LAM_MAIN]
    pomdp_main = compare(tasks, pom_main, base, oracle_saving)
    pomdp_main["reward_diff_at_lam_main"] = boot_ci(
        [(t.steps[i].solved - LAM_MAIN * t.steps[i].cost) - (t.steps[j].solved - LAM_MAIN * t.steps[j].cost)
         for t, i, j in zip(tasks, pom_main, base)])
    verifier_share = ((o_plain["cost_usd"] - o_ver["cost_usd"]) / o_plain["cost_usd"]
                      if o_plain["cost_usd"] > 0 else None)
    headline = "A" if primary["passes"] else "B"
    return {"n_tasks": len(tasks), "describe": describe(tasks),
            "plain_agent": {k: v for k, v in o_plain.items() if k != "per_task"},
            "oracle_stop": {k: v for k, v in o_orc.items() if k != "per_task"},
            "perfect_verifier": {k: v for k, v in o_ver.items() if k != "per_task"},
            "oracle_saving_usd": oracle_saving, "verifier_saving_share_of_spend": verifier_share,
            "primary_loto_rule": {**primary, "chosen_per_task": dict(zip((t.task_id for t in tasks), chosen))},
            "rules": rules, "any_fixed_rule_passes": any(r["passes"] for r in rules.values()),
            "pomdp_at_lam_main": pomdp_main, "lambda_sweep": sweep, "headline": headline}


# --- report ---------------------------------------------------------------------------------

def _f(x, nd=3, sign=False):
    return "n/a" if x is None else (f"{x:+.{nd}f}" if sign else f"{x:.{nd}f}")


def _rel(p: Path) -> str:
    p = Path(p).resolve()
    return str(p.relative_to(REPO)) if p.is_relative_to(REPO) else str(p)


def _ci(c):
    return f"{_f(c[0], sign=True)} [{_f(c[1], sign=True)}, {_f(c[2], sign=True)}]"


def write(res: dict, out: Path, skipped: list[str], runs: Path = RUNS) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=1, default=str))
    d, p = res["describe"], res["primary_loto_rule"]
    L = ["# STOPGRID: when is the agent done?", "",
         "AI-generated (Claude). Offline, no model calls. Generated by `python -m policies.stopgrid` from "
         f"`{_rel(runs)}/`. Implements `docs/STOPGRID_PLAN.md`; the analysis code was committed before the data. "
         f"Intervals: paired task bootstrap, 95%, {N_BOOT:,} draws, seed {SEED}.", ""]
    if skipped:
        L += [f"Skipped (incomplete): {', '.join(skipped)}.", ""]
    if res["headline"] == "A":
        L += ["## Decision (pre-registered): outcome A",
              f"Stopping is the decision that matters, and {_f(p['capture'] * 100, 0)}% of the oracle stop's saving "
              "is observable (leave-one-task-out rule).", ""]
    else:
        L += ["## Decision (pre-registered): outcome B",
              "Being done isn't visible in the agent's signals; its own submit is the best stop available. "
              f"A perfect verifier would save {_f((res['verifier_saving_share_of_spend'] or 0) * 100, 0)}% of spend.", ""]
    L += [f"Primary (rule chosen leave-one-task-out) vs plain agent: success diff {_ci(p['success_diff'])} "
          f"(needs lower bound ≥ {MAX_LOSS}); saving ${_f(p['saving_usd'], 4)} per task; capture "
          f"{_f(p['capture'])} (needs ≥ {MIN_CAPTURE}). Any single fixed rule passes: "
          f"{'yes' if res['any_fixed_rule_passes'] else 'no'} (multiple comparisons; not the decision).", "",
          "## When tasks are solved", "",
          f"{d['n']} tasks; solved at some step: {d['n_ever_solved']}; solved when the plain agent ends: "
          f"{d['n_solved_at_end']}; solved then broken later: {d['n_broken_after_solved']}. Share of spend after "
          f"the first solved step (tasks ever solved): {_f(d['share_of_spend_after_first_solved'])}.", "",
          "| Task | First solved | Ends | Submitted | Solved at end | Steps after | $ after | $ total |",
          "|---|---:|---:|:-:|:-:|---:|---:|---:|"]
    for r in d["tasks"]:
        L.append(f"| {r['task']} | {r['first_solved_step'] or '-'} | {r['end_step']} | {'y' if r['submitted'] else 'n'} | "
                 f"{'y' if r['solved_at_end'] else 'n'} | {r['steps_after_first_solved'] if r['steps_after_first_solved'] is not None else '-'} | "
                 f"{_f(r['usd_after_first_solved'], 4)} | {_f(r['usd_total'], 4)} |")
    L += ["", "## Stopping rules vs plain agent", "",
          f"Plain agent: success {_f(res['plain_agent']['success'])}, ${_f(res['plain_agent']['cost_usd'], 4)} per task. "
          f"Oracle stop (first solved step): success {_f(res['oracle_stop']['success'])}, "
          f"${_f(res['oracle_stop']['cost_usd'], 4)}. Perfect verifier: success {_f(res['perfect_verifier']['success'])}, "
          f"${_f(res['perfect_verifier']['cost_usd'], 4)}.", "",
          "Capture = saving ÷ the oracle stop's saving. It can exceed 1 when a rule also stops unsolved tasks early.", "",
          "| Rule | Success diff [95%] | Saving $/task | Capture | Passes |", "|---|---:|---:|---:|:-:|"]
    for name, r in [("chosen leave-one-task-out (primary)", p), ("stopping POMDP, λ=10", res["pomdp_at_lam_main"])] + \
            list(res["rules"].items()):
        L.append(f"| {name} | {_ci(r['success_diff'])} | {_f(r['saving_usd'], 4)} | {_f(r['capture'])} | "
                 f"{'yes' if r['passes'] else 'no'} |")
    lams = list(res["lambda_sweep"])
    L += ["", "## Reward (success − λ·$) by λ", "", "| Policy | " + " | ".join(f"λ={l}" for l in lams) + " |",
          "|---|" + "---:|" * len(lams)]
    for name in res["lambda_sweep"][lams[0]]:
        L.append(f"| {name} | " + " | ".join(_f(res["lambda_sweep"][l][name]) for l in lams) + " |")
    L += ["", "## Exploratory", "", "(Anything not fixed in this file before the data goes here.)", ""]
    (out / "REPORT.md").write_text("\n".join(L))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", type=Path, default=RUNS)
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    tasks, skipped = load(a.runs)
    res = analyze(tasks)
    write(res, a.out, skipped, a.runs)
    print(f"{len(tasks)} tasks; headline {res['headline']}; wrote {a.out}/REPORT.md")


if __name__ == "__main__":
    main()
