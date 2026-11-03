"""Shared helpers for the CS238 held-out behavioral tests (issue #5). AI-assisted (Claude).

Graders copy this directory into the repository under test as cs238_heldout/, next
to src/ and tests/, and run pytest from the repository root. The agent never sees it.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "src"


def fresh_python(code: str) -> subprocess.CompletedProcess:
    """Run code in a new interpreter that imports the package from this repo's src/."""
    env = dict(os.environ, PYTHONPATH=str(SRC))
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)


def assert_fresh_imports(*modules: str) -> None:
    """Each module must import on its own in a new interpreter.

    One process per module, so circular-import traps that depend on which module is
    imported first are caught (an in-process import would reuse whatever is cached).
    """
    for module in modules:
        proc = fresh_python(f"import {module}")
        assert proc.returncode == 0, f"`import {module}` failed in a fresh interpreter:\n{proc.stderr[-3000:]}"


def assert_not_importable(module: str) -> None:
    proc = fresh_python(f"import {module}")
    assert proc.returncode != 0 and "ModuleNotFoundError" in proc.stderr, f"{module} should no longer exist"


def spy(monkeypatch, module, name: str) -> list:
    """Wrap module.name so calls made through that module are recorded as (args, kwargs)."""
    original = getattr(module, name)
    calls: list = []

    def wrapper(*args, **kwargs):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    monkeypatch.setattr(module, name, wrapper)
    return calls


def assert_all_pass_log_true(calls: list, where: str) -> None:
    assert calls, f"{where} did not call the function at all"
    bad = [kw for _, kw in calls if kw.get("log") is not True]
    assert not bad, f"{where} called it without log=True: {bad}"
