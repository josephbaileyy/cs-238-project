"""Load benchmark/tasks.toml and resolve the local paths the other scripts share.

Everything large (the RefactorBench checkout, the per-repo snapshots and venvs)
lives in a cache directory outside this repo, so nothing big is committed:

    $CS238_CACHE (default ~/.cache/cs238)/
        refactorbench/        sparse checkout of RefactorBench at the pinned commit
        snapshots/<repo>/     a fresh git repo holding one snapshot (the agent's starting files)
        venvs/<repo>/         dependencies for that repo's test suite
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
MANIFEST_PATH = BENCH_DIR / "tasks.toml"


def cache_dir() -> Path:
    return Path(os.environ.get("CS238_CACHE", Path.home() / ".cache" / "cs238"))


def refactorbench_dir() -> Path:
    return cache_dir() / "refactorbench"


def snapshot_dir(repo: str) -> Path:
    return cache_dir() / "snapshots" / repo


def venv_dir(repo: str) -> Path:
    return cache_dir() / "venvs" / repo


@dataclass(frozen=True)
class Task:
    id: str
    repo: str          # "requests" or "flask"
    checker: str       # RefactorBench-relative path of the structural checker
    problem_dir: str   # e.g. "requests_refactor"

    def problem_path(self, variant: str = "base") -> str:
        """RefactorBench-relative path of the prompt for one variant."""
        return f"problems/{variant}_problems/{self.problem_dir}/{self.id}-task.txt"

    def prompt(self, variant: str = "base") -> str:
        """Prompt text for "base", "descriptive", "lazy", or our "lazy_names" variant."""
        if variant == "lazy_names":
            lazy = self.prompt("lazy")
            with open(BENCH_DIR / "prompts_lazy_names.toml", "rb") as f:
                required = tomllib.load(f)[self.id]["required"]
            return f"{lazy}\n\nRequired: {required}" if required else lazy
        return (refactorbench_dir() / self.problem_path(variant)).read_text().strip()


def load() -> dict:
    """Return the raw manifest plus a list of Task objects under key 'task_objs'."""
    with open(MANIFEST_PATH, "rb") as f:
        data = tomllib.load(f)
    repos = data["repos"]
    data["task_objs"] = [
        Task(id=t["id"], repo=t["repo"], checker=t["checker"],
             problem_dir=repos[t["repo"]]["problem_dir"])
        for t in data["tasks"]
    ]
    return data


TESTS_PATH = BENCH_DIR / "tests.toml"


def behavioral_file(task_id: str) -> str:
    """benchmark/behavioral/test_<task id with - and . as _>.py"""
    return "test_" + task_id.replace("-", "_").replace(".", "_") + ".py"


def test_spec(task: Task) -> dict:
    """Everything a grader needs for one task, with paths resolved (see tests.toml)."""
    with open(TESTS_PATH, "rb") as f:
        data = tomllib.load(f)
    spec = data["tasks"][task.id]
    fixed = spec.get("checker_fixed")
    return {
        "visible": spec["visible"],
        "deselect": data["repos"][task.repo]["deselect"],
        "checker_original": refactorbench_dir() / task.checker,
        "checker_fixed": BENCH_DIR / fixed if fixed else None,
        "behavioral_dir": BENCH_DIR / "behavioral",
        "behavioral_file": behavioral_file(task.id),
        "reference_patch": BENCH_DIR / "references" / f"{task.id}.patch",
        "mutants": spec.get("mutants", []),
        "alternatives": spec.get("alternatives", []),
    }


# --- combined tasks (Nov 10 difficulty probe; benchmark/combined.toml) -----------------

COMBINED_PATH = BENCH_DIR / "combined.toml"


@dataclass(frozen=True)
class CombinedTask:
    """Several RefactorBench tasks on one repository, done in a single episode."""
    id: str
    repo: str
    components: tuple          # Task objects, in prompt order
    split: str = "dev"
    kind: str = "combined"

    def prompt(self, variant: str = "base") -> str:
        parts = [f"Part {i}:\n{t.prompt(variant)}" for i, t in enumerate(self.components, start=1)]
        return (f"This task has {len(parts)} parts. Complete all of them in this repository.\n\n"
                + "\n\n".join(parts))


def load_combined() -> list[CombinedTask]:
    with open(COMBINED_PATH, "rb") as f:
        data = tomllib.load(f)
    tasks = {t.id: t for t in load()["task_objs"]}
    out = []
    for c in data["combined"]:
        comps = tuple(tasks[i] for i in c["components"])
        repos = {t.repo for t in comps}
        if len(repos) != 1:
            raise ValueError(f"{c['id']}: components span repos {repos}")
        out.append(CombinedTask(id=c["id"], repo=repos.pop(), components=comps, split=c.get("split", "dev")))
    return out


def combined_reference_patch(task_id: str) -> Path:
    return BENCH_DIR / "references" / "combined" / f"{task_id}.patch"


def _dedupe_groups(groups: list[list[str]]) -> list[list[str]]:
    out = []
    for g in groups:
        if list(g) not in out:
            out.append(list(g))
    return out


def combined_spec(task: CombinedTask) -> dict:
    comps = {t.id: test_spec(t) for t in task.components}
    first = next(iter(comps.values()))
    return {
        "kind": "combined",
        "visible": _dedupe_groups([g for s in comps.values() for g in s["visible"]]),
        "deselect": first["deselect"],
        "reference_patch": combined_reference_patch(task.id),
        "components": comps,
    }


def spec_for(task) -> dict:
    """Test spec for any task kind: a RefactorBench task, a combined task, or an issue task."""
    kind = getattr(task, "kind", "refactorbench")
    if kind == "combined":
        return combined_spec(task)
    if kind == "issue":
        import issues  # noqa: PLC0415  (benchmark/issues.py)
        return issues.spec(task)
    return test_spec(task)


def task_env(task) -> tuple[Path, Path, str]:
    """(snapshot repo, venv, base commit) for any task kind."""
    if getattr(task, "kind", "refactorbench") == "issue":
        import issues  # noqa: PLC0415
        return issues.snapshot_dir(task.id), issues.venv_dir(task.id), task.base_snapshot_commit
    return snapshot_dir(task.repo), venv_dir(task.repo), load()["repos"][task.repo]["base_commit"]


def all_tasks() -> list:
    """Every runnable task: RefactorBench, combined, and validated issue tasks."""
    import issues  # noqa: PLC0415
    return load()["task_objs"] + load_combined() + issues.load_tasks()
