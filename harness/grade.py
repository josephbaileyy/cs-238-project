"""Grade a checkpoint commit with visible or held-out tests (issues #5, #6).

Grading never touches the agent's workspace. Each grade exports the commit from the
CheckpointStore into a fresh temporary directory and runs pytest there, inside the
same sandbox the agent uses (no network, minimal env).

- visible(): the task's visible pytest groups (benchmark/tests.toml), run on the
  agent's own files, including any test files it edited.
- heldout(): never shown to the agent. Three parts, recorded separately:
    checker_original  RefactorBench's checker, untouched
    checker_fixed     our documented fix where an audit decision applies
                      (benchmark/CHECKER_AUDIT.md), otherwise the original again
    behavioral        benchmark/behavioral/ copied in as cs238_heldout/ (it starts with a
                      fresh-interpreter import of the package), plus the visible groups
                      re-run with the REFERENCE solution's versions of their test files
  all_passed_original / all_passed_fixed = behavioral AND that checker.

Held-out files exist only in the temporary copy, never in a workspace, and grading
has no side effects on branches. RefactorBench checkers open files by relative paths
like '../src/requests/utils.py', so they run one directory below the repo root.
"""

from __future__ import annotations

import shlex
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from .sandbox import WORKSPACE, SandboxEnvironment

CHECKER_DIR = "rb_check"   # one level below the repo root, as the checkers expect
HELDOUT_DIR = "cs238_heldout"


def _parse_junit(path: Path) -> dict:
    counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    failing = []
    if not path.exists():
        return {"counts": counts, "failing": [], "collected": False}
    for case in ET.parse(path).getroot().iter("testcase"):
        tags = {child.tag for child in case}
        test_id = f"{case.get('classname')}::{case.get('name')}"
        kind = "failed" if "failure" in tags else "error" if "error" in tags else \
            "skipped" if "skipped" in tags else "passed"
        counts[kind] += 1
        if kind in ("failed", "error"):
            failing.append(test_id)
    return {"counts": counts, "failing": sorted(failing), "collected": True}


def _normalize_groups(groups) -> list[list[str]]:
    """Accept one pytest invocation (list of str) or several (list of lists)."""
    if groups and all(isinstance(g, str) for g in groups):
        return [list(groups)]
    return [list(g) for g in groups]


def _pytest_in_copy(store, commit: str, venv: Path, groups, *, cwd: str = WORKSPACE, timeout: int,
                    overlay: dict[str, Path] | None = None, deselect: list[str] = (),
                    output_chars: int) -> dict:
    """Export `commit`, copy `overlay` files/dirs over it, run each pytest group in the sandbox.

    Counts are summed over groups; all_passed needs every group to pass.
    """
    groups = _normalize_groups(groups)
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="cs238-grade-") as tmp:
        copy_dir = store.export(commit, Path(tmp) / "repo")
        for rel, src in (overlay or {}).items():
            dest = copy_dir / rel
            if src.is_dir():
                shutil.rmtree(dest, ignore_errors=True)
                shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
        env = SandboxEnvironment(workspace=copy_dir, venv=venv, timeout=timeout)
        parts, outputs = [], []
        for i, group in enumerate(groups):
            junit = f".grade-junit-{i}.xml"
            args = list(group) + [a for d in deselect for a in ("--deselect", d)]
            cmd = (f"python -m pytest -q -p no:cacheprovider --junitxml={WORKSPACE}/{junit} "
                   + shlex.join(args))
            out = env.execute({"command": cmd}, cwd=cwd)
            part = _parse_junit(copy_dir / junit)
            c = part["counts"]
            part.update(args=group, exit_code=out["returncode"], timed_out=bool(out.get("exception_info")),
                        all_passed=part["collected"] and out["returncode"] == 0 and c["failed"] == 0 and c["error"] == 0)
            parts.append(part)
            outputs.append(out["output"])
    result = {
        "counts": {k: sum(p["counts"][k] for p in parts) for k in ("passed", "failed", "error", "skipped")},
        "failing": sorted(f for p in parts for f in p["failing"]),
        "collected": all(p["collected"] for p in parts),
        "all_passed": all(p["all_passed"] for p in parts),
        "exit_code": max((p["exit_code"] for p in parts), key=abs, default=0),
        "timed_out": any(p["timed_out"] for p in parts),
        "groups": [{k: p[k] for k in ("args", "counts", "all_passed", "exit_code")} for p in parts],
        "output_tail": "\n".join(outputs)[-output_chars:],
        "seconds": round(time.monotonic() - t0, 2),
    }
    return result


def visible(store, commit: str, venv: Path, groups, *, timeout: int, output_chars: int,
            deselect: list[str] = ()) -> dict:
    """Tests the agent is allowed to see (it can run them itself in /workspace)."""
    return _pytest_in_copy(store, commit, venv, groups, timeout=timeout, output_chars=output_chars,
                           deselect=deselect)


def checker(store, commit: str, venv: Path, checker_path: Path, *, timeout: int,
            output_chars: int = 4000) -> dict:
    """A RefactorBench-style structural checker: held-out, never shown to the agent."""
    # Some checker names contain dots and dashes (e.g. "debughelpers-to-helpers.py-test.py"),
    # which aren't importable module names, so the copy gets a fixed name.
    rel = f"{CHECKER_DIR}/test_checker.py"
    return _pytest_in_copy(store, commit, venv, ["test_checker.py"], cwd=f"{WORKSPACE}/{CHECKER_DIR}",
                           timeout=timeout, overlay={rel: checker_path}, output_chars=output_chars)


def _test_files(groups) -> list[str]:
    """Test file paths named in pytest groups (node ids reduced to their file)."""
    files = []
    for group in _normalize_groups(groups):
        for arg in group:
            path = arg.split("::")[0]
            if path.startswith("tests/") and path.endswith(".py") and path not in files:
                files.append(path)
    return files


def heldout(store, commit: str, venv: Path, *, checker_original: Path, checker_fixed: Path | None,
            behavioral_dir: Path, behavioral_file: str, groups, reference_commit: str,
            deselect: list[str] = (), timeout: int = 1800, output_chars: int = 4000) -> dict:
    """All held-out grading for one state. Records the original AND the fixed checker.

    Behavioral part (team decision, Nov 2): our tests in behavioral_dir (copied in as
    cs238_heldout/, starting with a fresh-interpreter import), plus the visible groups
    re-run with the reference solution's versions of their test files, so an agent can't
    pass them by editing tests.
    """
    original = checker(store, commit, venv, checker_original, timeout=timeout)
    fixed = checker(store, commit, venv, checker_fixed, timeout=timeout) if checker_fixed else original
    with tempfile.TemporaryDirectory(prefix="cs238-ref-") as tmp:
        ref_dir = store.export(reference_commit, Path(tmp) / "ref")
        overlay = {f: ref_dir / f for f in _test_files(groups) if (ref_dir / f).exists()}
        overlay[HELDOUT_DIR] = behavioral_dir
        behavioral = _pytest_in_copy(
            store, commit, venv, _normalize_groups(groups) + [[f"{HELDOUT_DIR}/{behavioral_file}"]],
            timeout=timeout, overlay=overlay, deselect=deselect, output_chars=output_chars)
    return {
        "checker_original": original,
        "checker_fixed": fixed,
        "checker_fixed_is_original": checker_fixed is None,
        "behavioral": behavioral,
        "all_passed_original": behavioral["all_passed"] and original["all_passed"],
        "all_passed_fixed": behavioral["all_passed"] and fixed["all_passed"],
    }


def commit_from_patch(store, patch: Path, workdir: Path, message: str, *, base: str | None = None) -> str:
    """Apply a patch to a fresh workspace (at `base`, default the original) and snapshot it."""
    ws = store.restore(base, workdir) if base else store.new_workspace(workdir)
    subprocess.run(["git", "apply", "--whitespace=nowarn", str(patch)], cwd=ws, check=True,
                   capture_output=True, text=True)
    commit = store.snapshot(ws, None, message)
    shutil.rmtree(ws)
    return commit
