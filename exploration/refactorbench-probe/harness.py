"""RefactorBench feasibility probe (AI-written by Claude Code; exploratory, see PROTOCOL.md).

Usage:
  python harness.py baseline              # behavioral baseline + checker sanity on unmodified repo
  python harness.py run [task ...]        # run worker on tasks (default: all)
  python harness.py report                # summarize results
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRATCH = HERE.parent
RB = SCRATCH / "ext" / "rb"
BASE_REPO = SCRATCH / "base"          # pristine copy of repositories/requests_refactor
VENV_BIN = SCRATCH / "venv" / "bin"
RUNS = HERE / "runs"

MODEL = "haiku"
TURNS_PER_INTERVAL = 12
N_INTERVALS = 3
PYTEST_TIMEOUT = 900
WORKER_TIMEOUT = 1800

TASKS = {
    "new-cookie-utils-class": "cookie-utils.py",
    "add-log-parameter-get-encoding-from-headers": "get-encoding-from-headers.py",
    "add-log-parameter-resolve-proxies": "resolve-proxies.py",
    "move-hooks-sessions": "move-hooks-sessions.py",
    "split-warnings-exceptions": "requests-warnings.py",
}

PREAMBLE = """You are working in a checkout of the Python `requests` library (package source in src/requests, tests in tests/).
Complete the refactoring task below across the whole repository. You can run the test suite with:
    python -m pytest tests -q -p no:cacheprovider
To delete a file, run `rm <path>` as its own command (not chained with && or ;).
When you are completely finished, reply with a short summary that ends with the word DONE.

Task: """
CONTINUE_MSG = "Continue working on the task. When you are completely finished, reply with a short summary that ends with the word DONE."

ALLOWED = ["Read(./**)", "Edit(./**)", "Write(./**)", "Glob", "Grep",
           "Bash(python -m pytest:*)", "Bash(python3 -m pytest:*)",
           "Bash(rm src/*)", "Bash(rm tests/*)"]  # v2: allow deleting files inside the repo
DISALLOWED = ["WebFetch", "WebSearch", "Agent", "Task", "NotebookEdit"]


def env_for(ws: Path) -> dict:
    e = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
    e["PATH"] = f"{VENV_BIN}:{e.get('PATH', '')}"
    e["PYTHONPATH"] = str(ws / "src")
    e["PYTHONDONTWRITEBYTECODE"] = "1"
    return e


def sh(cmd, cwd, **kw):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, **kw)


# ---------- evaluation ----------
RUNNER = r'''
import importlib.util, json, sys, unittest
spec = importlib.util.spec_from_file_location("rb_check", sys.argv[1])
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
suite = unittest.defaultTestLoader.loadTestsFromModule(mod)
res = unittest.TestResult(); suite.run(res)
print(json.dumps({"ran": res.testsRun,
  "failures": [(str(t), m.strip().splitlines()[-1]) for t, m in res.failures],
  "errors": [(str(t), m.strip().splitlines()[-1]) for t, m in res.errors]}))
'''


def structural(ws: Path, task: str) -> dict:
    checker = RB / "tests" / "requests_refactor" / TASKS[task]
    # checkers use paths like ../src/requests/utils.py, so cwd must be <repo>/tests
    r = sh([str(VENV_BIN / "python"), "-c", RUNNER, str(checker)], cwd=ws / "tests",
           env=env_for(ws), timeout=120)
    try:
        d = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"passed": False, "harness_error": (r.stderr or r.stdout)[-800:]}
    d["passed"] = d["ran"] > 0 and not d["failures"] and not d["errors"]
    return d


def behavioral(ws: Path, out_xml: Path) -> dict:
    t0 = time.time()
    try:
        r = sh([str(VENV_BIN / "python"), "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider",
                f"--junitxml={out_xml}"], cwd=ws, env=env_for(ws), timeout=PYTEST_TIMEOUT)
    except subprocess.TimeoutExpired:
        return {"timeout": True, "seconds": PYTEST_TIMEOUT}
    d = {"exit": r.returncode, "seconds": round(time.time() - t0, 1), "tail": r.stdout[-600:]}
    if out_xml.exists():
        s = ET.parse(out_xml).getroot()
        s = s.find("testsuite") if s.tag == "testsuites" else s
        for k in ("tests", "failures", "errors", "skipped"):
            d[k] = int(s.get(k, 0))
        d["failed_ids"] = sorted(
            f"{c.get('classname')}::{c.get('name')}" for c in s.iter("testcase")
            if c.find("failure") is not None or c.find("error") is not None)
    return d


def behavioral_ok(b: dict, base: dict) -> bool:
    if b.get("timeout") or "tests" not in b or b.get("exit") in (2, 3, 4):  # interrupted/usage/collection
        return False
    return b["failures"] + b["errors"] <= base["failures"] + base["errors"]


# ---------- worker ----------
def worker(ws: Path, prompt: str, session: str | None, log: Path) -> dict:
    cmd = ["claude", "-p", prompt, "--model", MODEL, "--output-format", "json",
           "--max-turns", str(TURNS_PER_INTERVAL), "--setting-sources", "",
           "--strict-mcp-config", "--disable-slash-commands", "--permission-prompts", "none",
           "--allowedTools", *ALLOWED, "--disallowedTools", *DISALLOWED]
    if session:
        cmd += ["--resume", session]
    t0 = time.time()
    try:
        r = sh(cmd, cwd=ws, env=env_for(ws), timeout=WORKER_TIMEOUT, stdin=subprocess.DEVNULL)
        out, err, code = r.stdout, r.stderr, r.returncode
    except subprocess.TimeoutExpired as e:
        out, err, code = (e.stdout or ""), "TIMEOUT", -1
        out = out.decode() if isinstance(out, bytes) else out
    log.write_text(json.dumps({"cmd": cmd, "stdout": out, "stderr": err, "code": code}, indent=1))
    try:
        d = json.loads(out)
    except Exception:
        d = {"parse_error": True}
    return {"code": code, "wall": round(time.time() - t0, 1), "session_id": d.get("session_id"),
            "subtype": d.get("subtype"), "num_turns": d.get("num_turns"),
            "cost_usd": d.get("total_cost_usd"), "usage": d.get("usage"),
            "result": (d.get("result") or "")[-1500:],
            "claimed_done": ((d.get("result") or "").strip().splitlines() or [""])[-1].strip(" .!*`") == "DONE"}


def snapshot(ws: Path, label: str) -> str:
    sh(["git", "add", "-A"], cwd=ws)
    sh(["git", "-c", "user.name=probe", "-c", "user.email=probe@local", "commit", "-q",
        "--allow-empty", "-m", label], cwd=ws)
    return sh(["git", "rev-parse", "HEAD"], cwd=ws).stdout.strip()


def diffstat(ws: Path) -> str:
    return sh(["git", "diff", "--shortstat", "baseline", "HEAD"], cwd=ws).stdout.strip()


# ---------- commands ----------
def cmd_baseline():
    RUNS.mkdir(parents=True, exist_ok=True)
    b = behavioral(BASE_REPO, RUNS / "baseline_junit.xml")
    checks = {t: structural(BASE_REPO, t) for t in TASKS}
    out = {"behavioral": b, "structural_on_unmodified": checks}
    (RUNS / "baseline.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({"behavioral": {k: b.get(k) for k in ("tests", "failures", "errors", "skipped", "seconds", "exit")},
                      "checker_passes_unmodified": {t: c["passed"] for t, c in checks.items()}}, indent=1))


def cmd_run(tasks):
    base = json.loads((RUNS / "baseline.json").read_text())["behavioral"]
    for task in tasks:
        rd = RUNS / task
        if rd.exists():
            shutil.rmtree(rd)
        ws = rd / "ws"
        shutil.copytree(BASE_REPO, ws)
        sh(["git", "init", "-q"], cwd=ws)
        snapshot(ws, "baseline")
        sh(["git", "tag", "baseline"], cwd=ws)
        prompt = PREAMBLE + (RB / "problems/base_problems/requests_refactor" / f"{task}-task.txt").read_text().strip()
        session, cps = None, []
        for i in range(1, N_INTERVALS + 1):
            w = worker(ws, prompt if i == 1 else CONTINUE_MSG, session, rd / f"worker_{i}.json")
            session = w["session_id"] or session
            commit = snapshot(ws, f"checkpoint {i}")
            s = structural(ws, task)
            b = behavioral(ws, rd / f"junit_{i}.xml")
            cp = {"interval": i, "commit": commit, "diff": diffstat(ws), "worker": w, "structural": s,
                  "behavioral": b, "behavioral_ok": behavioral_ok(b, base)}
            cp["accepted"] = s["passed"] and cp["behavioral_ok"]
            cps.append(cp)
            print(f"{task} cp{i}: struct={s['passed']} behav={cp['behavioral_ok']} "
                  f"done={w['claimed_done']} turns={w['num_turns']} cost={w['cost_usd']} {cp['diff']}", flush=True)
            (rd / "checkpoints.json").write_text(json.dumps(cps, indent=1))
            if w["claimed_done"] or not w["session_id"]:
                break


def tokens(u: dict | None) -> dict:
    u = u or {}
    d = {"fresh_in": u.get("input_tokens", 0), "cache_write": u.get("cache_creation_input_tokens", 0),
         "cache_read": u.get("cache_read_input_tokens", 0), "out": u.get("output_tokens", 0)}
    d["total"] = sum(d.values())
    return d


def cmd_report():
    base = json.loads((RUNS / "baseline.json").read_text())["behavioral"]
    print(f"baseline: {base.get('tests')} tests, {base.get('failures')} failures, {base.get('errors')} errors\n")
    tot_cost, tot_tok, tot_out = 0.0, 0, 0
    for task in TASKS:
        f = RUNS / task / "checkpoints.json"
        if not f.exists():
            continue
        for cp in json.loads(f.read_text()):
            w, b, s = cp["worker"], cp["behavioral"], cp["structural"]
            tot_cost += w.get("cost_usd") or 0
            t = tokens(w.get("usage"))
            tot_tok += t["total"]
            tot_out += t["out"]
            sf = [m for _, m in s.get("failures", []) + s.get("errors", [])]
            print(f"{task:45s} cp{cp['interval']} accepted={cp['accepted']!s:5} struct={s['passed']!s:5} "
                  f"behav={cp['behavioral_ok']!s:5} (fail+err={b.get('failures', '?')}+{b.get('errors', '?')}) "
                  f"done={w['claimed_done']!s:5} turns={w['num_turns']} tokens={t['total']:,} "
                  f"(out {t['out']:,}, cache_read {t['cache_read']:,}) ${w.get('cost_usd') or 0:.3f}")
            for m in sf[:3]:
                print(f"{'':50s}checker: {m[:150]}")
    print(f"\ntotal tokens (in+cache+out): {tot_tok:,}   output tokens: {tot_out:,}   reported cost: ${tot_cost:.2f}")


if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else "report"
    if c == "baseline":
        cmd_baseline()
    elif c == "run":
        cmd_run(sys.argv[2:] or list(TASKS))
    else:
        cmd_report()
