"""SWE-rebench issue tasks for the Nov 10 difficulty probe. AI-assisted (Claude).

    python3 benchmark/issues.py extract PARQUET...      # selected rows -> benchmark/issues/<id>.json
    python3 benchmark/issues.py build [ID ...]          # snapshot repo + venv per task
    ~/.cache/cs238/venvs/harness/bin/python benchmark/issues.py validate [ID ...]

Source: nebius/SWE-rebench-leaderboard (Hugging Face, CC BY 4.0), monthly splits
2026_02 and 2026_03. Those tasks predate Claude Haiku 5.5's June 2026 training cutoff,
so they are fresher than RefactorBench but not guaranteed unseen.

How a task runs here (no Docker in our workspace):
- Snapshot: the repo's files at base_commit, committed into a fresh one-commit git repo
  with a fixed author and date. The agent never sees upstream history, so it can't
  find the fix with `git log` (a known SWE-bench Pro leak).
- Venv: SWE-rebench's own install commands, run with uv on a copy of the snapshot at
  the host path /workspace. Editable installs therefore point at /workspace, which is
  exactly where every sandboxed branch (and every grading copy) is mounted.
- Visible tests: the existing test files the upstream test patch touches.
- Held-out: the upstream test patch's files are copied over the agent's, then
  FAIL_TO_PASS and PASS_TO_PASS are run; solved = all of them pass.
- Validation: on the original files some FAIL_TO_PASS fail and PASS_TO_PASS pass; with
  the upstream fix everything passes, twice (flakiness check). Failing tasks are dropped.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
ISSUES_DIR = BENCH_DIR / "issues"
SELECTION = BENCH_DIR / "issues.toml"
BUILD_LOCK = BENCH_DIR / "issues_build.json"
SNAPSHOT_ENV = {"GIT_AUTHOR_NAME": "cs238", "GIT_AUTHOR_EMAIL": "cs238@example.invalid",
                "GIT_COMMITTER_NAME": "cs238", "GIT_COMMITTER_EMAIL": "cs238@example.invalid",
                "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
HOST_WORKSPACE = Path("/workspace")   # same path the sandbox mounts every branch at


def cache_dir() -> Path:
    return Path(os.environ.get("CS238_CACHE", Path.home() / ".cache" / "cs238")) / "issues"


def snapshot_dir(task_id: str) -> Path:
    return cache_dir() / "snapshots" / task_id


def venv_dir(task_id: str) -> Path:
    return cache_dir() / "venvs" / task_id


@dataclass(frozen=True)
class IssueTask:
    id: str
    repo: str
    split: str
    base_snapshot_commit: str
    kind: str = "issue"

    def data(self) -> dict:
        return json.loads((ISSUES_DIR / f"{self.id}.json").read_text())

    def prompt(self, variant: str = "base") -> str:
        d = self.data()
        text = d["problem_statement"].strip()
        if d.get("interface"):
            text += "\n\nInterface:\n" + d["interface"].strip()
        return text


def selection() -> list[dict]:
    with open(SELECTION, "rb") as f:
        return tomllib.load(f)["tasks"]


def load_tasks(only_valid: bool = True) -> list[IssueTask]:
    lock = json.loads(BUILD_LOCK.read_text()) if BUILD_LOCK.exists() else {}
    out = []
    for s in selection():
        b = lock.get(s["id"], {})
        if only_valid and (not b.get("valid") or s.get("exclude")):
            continue
        out.append(IssueTask(id=s["id"], repo=json.loads((ISSUES_DIR / f"{s['id']}.json").read_text())["repo"],
                             split=s["split"], base_snapshot_commit=b.get("snapshot_commit", "")))
    return out


def _test_files(patch: str) -> list[str]:
    return sorted(set(re.findall(r"^diff --git a/(\S+) b/", patch, flags=re.M)))


def _collectable(node_id: str) -> bool:
    return node_id.count("[") == node_id.count("]")


def spec(task: IssueTask) -> dict:
    d = task.data()
    touched = _test_files((ISSUES_DIR / f"{task.id}.tests.patch").read_text())
    snap = snapshot_dir(task.id)
    existing = [f for f in touched if f.endswith(".py") and (snap / f).exists()]
    p2p_files = sorted({t.split("::")[0] for t in d["PASS_TO_PASS"]})
    visible = existing or p2p_files[:3]
    return {
        "kind": "issue",
        "visible": [visible] if visible else [["--co", "-q"]],
        "deselect": [],
        "reference_patch": ISSUES_DIR / f"{task.id}.patch",
        "tests_patch": ISSUES_DIR / f"{task.id}.tests.patch",
        "tests_touched": touched,
        # SWE-rebench's log parser truncates some parametrized ids at a space
        # ("test_x[no"); pytest can't collect those, so they are dropped.
        "fail_to_pass": [i for i in d["FAIL_TO_PASS"] if _collectable(i)],
        "pass_to_pass": [i for i in d["PASS_TO_PASS"] if _collectable(i)],
    }


# --- extract -----------------------------------------------------------------------

def extract(parquets: list[str]) -> None:
    import pandas as pd  # noqa: PLC0415  (only needed here)
    df = pd.concat([pd.read_parquet(p) for p in parquets])
    ISSUES_DIR.mkdir(exist_ok=True)
    wanted = {s["id"] for s in selection()}
    for _, r in df[df.instance_id.isin(wanted)].iterrows():
        ic = r["install_config"]
        d = {"instance_id": r["instance_id"], "repo": r["repo"], "base_commit": r["base_commit"],
             "created_at": str(r["created_at"]), "problem_statement": r["problem_statement"],
             "interface": r["interface"] or "", "FAIL_TO_PASS": list(r["FAIL_TO_PASS"]),
             "PASS_TO_PASS": list(r["PASS_TO_PASS"]),
             "install": {"python": ic.get("python"), "install": ic.get("install"),
                         "pre_install": list(ic["pre_install"]) if ic.get("pre_install") is not None else [],
                         "test_cmd": ic.get("test_cmd")},
             "source": "nebius/SWE-rebench-leaderboard (CC BY 4.0)"}
        (ISSUES_DIR / f"{r['instance_id']}.json").write_text(json.dumps(d, indent=1) + "\n")
        (ISSUES_DIR / f"{r['instance_id']}.patch").write_text(r["patch"])
        (ISSUES_DIR / f"{r['instance_id']}.tests.patch").write_text(r["test_patch"])
        print("extracted", r["instance_id"])
    missing = wanted - set(df.instance_id)
    if missing:
        sys.exit(f"not found: {sorted(missing)}")


# --- build -------------------------------------------------------------------------

def _run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def build_one(task_id: str, log) -> dict:
    d = json.loads((ISSUES_DIR / f"{task_id}.json").read_text())
    root = cache_dir()
    src = root / "src" / task_id
    if not (src / ".git").exists():
        src.parent.mkdir(parents=True, exist_ok=True)
        _run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", f"https://github.com/{d['repo']}", str(src)])
    _run(["git", "checkout", "-q", "--force", d["base_commit"]], cwd=src)
    if (src / ".gitmodules").exists():
        subprocess.run(["git", "submodule", "update", "--init", "--recursive", "-q"], cwd=src)  # best effort
    # one-commit snapshot, no upstream history
    snap = snapshot_dir(task_id)
    if snap.exists():
        shutil.rmtree(snap)
    shutil.copytree(src, snap, ignore=shutil.ignore_patterns(".git"), symlinks=True)
    env = {**os.environ, **SNAPSHOT_ENV}
    _run(["git", "init", "-q", "-b", "main"], cwd=snap)
    _run(["git", "add", "-A", "-f"], cwd=snap)
    _run(["git", "commit", "-q", "-m", f"snapshot {d['repo']}@{d['base_commit'][:12]}"], cwd=snap, env=env)
    commit = _run(["git", "rev-parse", "HEAD"], cwd=snap).stdout.strip()
    # venv: install from a copy at /workspace so editable installs point there
    venv = venv_dir(task_id)
    if venv.exists():
        shutil.rmtree(venv)
    py = d["install"]["python"] or "3.12"
    _run(["uv", "venv", "-q", "-p", py, str(venv)])
    if HOST_WORKSPACE.exists():
        shutil.rmtree(HOST_WORKSPACE)
    shutil.copytree(snap, HOST_WORKSPACE, ignore=shutil.ignore_patterns(".git"), symlinks=True)
    install = d["install"]["install"]
    install = re.sub(r"\bpython -m pip install\b", "uv pip install", install)
    install = re.sub(r"(?<!uv )\bpip install\b", "uv pip install", install)
    ienv = {**os.environ, "VIRTUAL_ENV": str(venv), "PATH": f"{venv}/bin:{os.environ['PATH']}",
            "SETUPTOOLS_SCM_PRETEND_VERSION": "99.0.0", "UV_HTTP_TIMEOUT": "120"}
    p = subprocess.run(["bash", "-c", install + " && uv pip install -q pytest"], cwd=HOST_WORKSPACE,
                       env=ienv, capture_output=True, text=True, timeout=1500)
    log.write(f"== {task_id}\n$ {install}\n{p.stdout[-3000:]}\n{p.stderr[-3000:]}\n")
    shutil.rmtree(HOST_WORKSPACE, ignore_errors=True)
    if p.returncode:
        return {"snapshot_commit": commit, "installed": False, "valid": False, "why": "install failed"}
    return {"snapshot_commit": commit, "installed": True}


def build(ids: list[str]) -> None:
    lock = json.loads(BUILD_LOCK.read_text()) if BUILD_LOCK.exists() else {}
    ids = ids or [s["id"] for s in selection()]
    with open(cache_dir().parent / "issues_build.log", "a") as log:
        for i in ids:
            try:
                lock[i] = {**lock.get(i, {}), **build_one(i, log)}
            except Exception as e:  # noqa: BLE001  (record and move on to the next task)
                lock[i] = {"installed": False, "valid": False, "why": f"{type(e).__name__}: {str(e)[-300:]}"}
            print(i, lock[i], flush=True)
            BUILD_LOCK.write_text(json.dumps(lock, indent=1, sort_keys=True) + "\n")


# --- grading and validation ----------------------------------------------------------

def heldout(store, commit: str, venv: Path, spec_: dict, tests_commit: str, *, timeout: int = 1800,
            output_chars: int = 4000) -> dict:
    """Copy the upstream test patch's files over the state, run FAIL_TO_PASS + PASS_TO_PASS."""
    sys.path.insert(0, str(BENCH_DIR.parent))
    from harness import grade  # noqa: PLC0415
    with tempfile.TemporaryDirectory(prefix="cs238-issue-") as tmp:
        tdir = store.export(tests_commit, Path(tmp) / "tests")
        overlay = {f: tdir / f for f in spec_["tests_touched"] if (tdir / f).exists()}
        groups = [spec_["fail_to_pass"]] + ([spec_["pass_to_pass"]] if spec_["pass_to_pass"] else [])
        r = grade._pytest_in_copy(store, commit, venv, groups, timeout=timeout, overlay=overlay,
                                  output_chars=output_chars)
    f2p = r["groups"][0]
    p2p = r["groups"][1] if len(r["groups"]) > 1 else {"all_passed": True, "counts": {}}
    ok = f2p["all_passed"] and p2p["all_passed"]
    part = {"counts": r["counts"], "all_passed": ok, "exit_code": r["exit_code"], "timed_out": r["timed_out"]}
    return {"checker_original": part, "checker_fixed": part, "checker_fixed_is_original": True,
            "behavioral": {**part, "failing": r["failing"][:10]},
            "fail_to_pass": f2p, "pass_to_pass": p2p,
            "all_passed_original": ok, "all_passed_fixed": ok}


def validate(ids: list[str]) -> None:
    sys.path.insert(0, str(BENCH_DIR.parent))
    import harness  # noqa: F401,PLC0415
    from harness import grade, store as hstore  # noqa: PLC0415
    lock = json.loads(BUILD_LOCK.read_text())
    for t in load_tasks(only_valid=False):
        if ids and t.id not in ids:
            continue
        b = lock.get(t.id, {})
        if not b.get("installed"):
            continue
        sp = spec(t)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            st = hstore.CheckpointStore(tmp / "store.git", snapshot_dir(t.id), b["snapshot_commit"])
            try:
                gold = grade.commit_from_patch(st, sp["reference_patch"], tmp / "g", "gold")
                tests = grade.commit_from_patch(st, sp["tests_patch"], tmp / "t", "tests")
            except subprocess.CalledProcessError as e:
                b.update(valid=False, why=f"patch does not apply: {e.stderr[-200:]}")
                continue
            base_r = heldout(st, b["snapshot_commit"], venv_dir(t.id), sp, tests)
            gold_r = [heldout(st, gold, venv_dir(t.id), sp, tests) for _ in range(2)]
            vis = grade.visible(st, b["snapshot_commit"], venv_dir(t.id), sp["visible"], timeout=900, output_chars=500)
        why = []
        if base_r["fail_to_pass"]["all_passed"]:
            why.append("FAIL_TO_PASS already pass on the original")
        if not base_r["pass_to_pass"]["all_passed"]:
            why.append(f"PASS_TO_PASS fail on the original ({base_r['pass_to_pass'].get('counts')})")
        for g in gold_r:
            if not g["all_passed_fixed"]:
                why.append(f"upstream fix fails ({g['fail_to_pass']['counts']}, {g['pass_to_pass'].get('counts')})")
                break
        b.update(valid=not why, why="; ".join(why) or "ok", visible_counts=vis["counts"],
                 visible_seconds=vis["seconds"], base_f2p=base_r["fail_to_pass"]["counts"],
                 gold_f2p=gold_r[0]["fail_to_pass"]["counts"])
        print(t.id, b["valid"], b["why"], flush=True)
        lock[t.id] = b
        BUILD_LOCK.write_text(json.dumps(lock, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:]
    {"extract": extract, "build": build, "validate": validate}[cmd](rest)
