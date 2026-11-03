"""Build one venv per repo and run each repo's existing test suite (issue #4).

Usage:  python3 benchmark/setup_env.py [--python python3.12] [--repo requests]

Run fetch.py first. For each repo this:
1. creates venvs/<repo>/ with the given interpreter and installs exactly the
   pinned lock file (benchmark/env/<repo>.lock.txt, --no-deps so nothing floats);
2. checks out the snapshot commit into a throwaway git worktree, which is how the
   harness will run tests, so the snapshot repo itself stays clean;
3. runs the repo's own pytest suite with <worktree>/src on PYTHONPATH, so the
   tests import the snapshot's code rather than an installed copy;
4. writes benchmark/setup_report.json with timings, pass/fail counts and the IDs of
   tests that already fail before any edit.

The tests that fail at baseline matter later: the visible test set (#5) must leave
out tests that fail regardless of the agent, or every branch would look broken.
Some failures depend on the machine (e.g. tests that need internet access), so the
report records the platform; rerun this on any machine that will collect data.
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manifest  # noqa: E402
import testenv  # noqa: E402

LOCK_DIR = manifest.BENCH_DIR / "env"
REPORT_PATH = manifest.BENCH_DIR / "setup_report.json"
PYTEST_TIMEOUT_S = 1800


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def build_venv(repo: str, python: str) -> tuple[Path, float]:
    venv = manifest.venv_dir(repo)
    if venv.exists():
        shutil.rmtree(venv)
    t0 = time.monotonic()
    run([python, "-m", "venv", str(venv)])
    py = venv / "bin" / "python"
    run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check",
         "--no-deps", "-r", str(LOCK_DIR / f"{repo}.lock.txt")])
    return py, time.monotonic() - t0


def parse_junit(path: Path) -> dict:
    """Return counts and the IDs of failed/errored tests from a JUnit XML file."""
    counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    failing = []
    for case in ET.parse(path).getroot().iter("testcase"):
        test_id = f"{case.get('classname')}::{case.get('name')}"
        tags = {child.tag for child in case}
        if "failure" in tags:
            counts["failed"] += 1
            failing.append(test_id)
        elif "error" in tags:
            counts["error"] += 1
            failing.append(test_id)
        elif "skipped" in tags:
            counts["skipped"] += 1
        else:
            counts["passed"] += 1
    return {"counts": counts, "failing": sorted(failing)}


def run_suite(repo: str, py: Path) -> dict:
    snap = manifest.snapshot_dir(repo)
    with tempfile.TemporaryDirectory(prefix=f"cs238-{repo}-") as tmp:
        wt = Path(tmp) / "wt"
        t_wt = time.monotonic()
        run(["git", "worktree", "add", "-q", "--detach", str(wt), "HEAD"], cwd=snap)
        worktree_s = time.monotonic() - t_wt  # per-branch setup cost in the harness
        try:
            junit = Path(tmp) / "junit.xml"
            home = Path(tmp) / "home"
            home.mkdir()
            env = testenv.minimal_env(wt, manifest.venv_dir(repo), home)
            t0 = time.monotonic()
            proc = subprocess.run(
                [str(py), "-m", "pytest", "-q", "-p", "no:cacheprovider",
                 f"--junitxml={junit}"],
                cwd=wt, env=env, capture_output=True, text=True, timeout=PYTEST_TIMEOUT_S)
            elapsed = time.monotonic() - t0
            if not junit.exists():  # collection crashed before writing results
                return {"exit_code": proc.returncode, "seconds": round(elapsed, 1),
                        "error": proc.stdout[-3000:] + proc.stderr[-3000:]}
            result = parse_junit(junit)
            result.update(exit_code=proc.returncode, seconds=round(elapsed, 1),
                          worktree_seconds=round(worktree_s, 2),
                          summary=proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "")
            return result
        finally:
            run(["git", "worktree", "remove", "--force", str(wt)], cwd=snap)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default=sys.executable,
                    help="interpreter for the venvs (Python 3.12 recommended; locks target it)")
    ap.add_argument("--repo", action="append", help="limit to one repo (repeatable)")
    args = ap.parse_args()

    data = manifest.load()
    repos = args.repo or list(data["repos"])
    report = json.loads(REPORT_PATH.read_text()) if REPORT_PATH.exists() else {"repos": {}}
    py_version = run([args.python, "-c", "import platform; print(platform.python_version())"]).stdout.strip()
    report["machine"] = {"platform": platform.platform(), "python": py_version}

    for repo in repos:
        print(f"[{repo}] building venv ...", flush=True)
        py, install_s = build_venv(repo, args.python)
        print(f"[{repo}] venv ready in {install_s:.0f}s; running existing test suite ...", flush=True)
        suite = run_suite(repo, py)
        report["repos"][repo] = {
            "snapshot_commit": data["repos"][repo]["base_commit"],
            "install_seconds": round(install_s, 1),
            "suite": suite,
        }
        c = suite.get("counts", {})
        print(f"[{repo}] suite: {c} in {suite['seconds']}s (exit {suite['exit_code']})", flush=True)

    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n")
    print(f"wrote {REPORT_PATH}")


if __name__ == "__main__":
    main()
