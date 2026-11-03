"""Grade a checkpoint commit with visible or held-out tests (issue #6).

Grading never touches the agent's workspace. Each grade exports the commit from
the CheckpointStore into a fresh temporary directory and runs pytest there, inside
the same sandbox the agent uses (no network, minimal env). Consequences:
- Held-out files (the RefactorBench checker, and #5's behavioral tests later) exist
  only in that temporary copy. They are never in any workspace, so no branch can
  read them.
- Grading has no side effects on a branch: test caches or stray files written while
  grading disappear with the temporary copy.

RefactorBench checkers open files by relative paths like '../src/requests/utils.py',
so they run with the working directory one level below the repository root.

Which tests are "visible" is decided in #5. Here it is just a list of pytest arguments.
"""

from __future__ import annotations

import shutil
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .sandbox import WORKSPACE, SandboxEnvironment

CHECKER_DIR = "rb_check"   # one level below the repo root, as the checkers expect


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


def _pytest_in_copy(store, commit: str, venv: Path, pytest_args: list[str], *,
                    cwd: str = WORKSPACE, timeout: int, extra_files: dict[str, Path] | None = None,
                    output_chars: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="cs238-grade-") as tmp:
        copy_dir = store.export(commit, Path(tmp) / "repo")
        for rel, src in (extra_files or {}).items():
            dest = copy_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
        env = SandboxEnvironment(workspace=copy_dir, venv=venv, timeout=timeout)
        args = " ".join(pytest_args)
        cmd = f"python -m pytest -q -p no:cacheprovider --junitxml={WORKSPACE}/.grade-junit.xml {args}"
        out = env.execute({"command": cmd}, cwd=cwd)
        result = _parse_junit(copy_dir / ".grade-junit.xml")
    result.update(exit_code=out["returncode"], output_tail=out["output"][-output_chars:],
                  timed_out=bool(out.get("exception_info")))
    c = result["counts"]
    result["all_passed"] = result["collected"] and out["returncode"] == 0 and c["failed"] == 0 and c["error"] == 0
    return result


def visible(store, commit: str, venv: Path, pytest_args: list[str], *, timeout: int,
            output_chars: int) -> dict:
    """Tests the agent is allowed to see (it can run them itself in /workspace)."""
    return _pytest_in_copy(store, commit, venv, pytest_args, timeout=timeout, output_chars=output_chars)


def checker(store, commit: str, venv: Path, checker_path: Path, *, timeout: int,
            output_chars: int = 4000) -> dict:
    """RefactorBench's structural checker for the task: held-out, never shown to the agent."""
    # Some checker names contain dots and dashes (e.g. "debughelpers-to-helpers.py-test.py"),
    # which aren't importable module names, so the copy gets a fixed name.
    rel = f"{CHECKER_DIR}/test_checker.py"
    return _pytest_in_copy(store, commit, venv, ["test_checker.py"], cwd=f"{WORKSPACE}/{CHECKER_DIR}",
                           timeout=timeout, extra_files={rel: checker_path}, output_chars=output_chars)
