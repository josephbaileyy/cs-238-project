"""Fetch the pinned RefactorBench data and turn each repo snapshot into a git repo.

Usage:  python3 benchmark/fetch.py

Steps (all idempotent; safe to re-run):
1. Fetch only the pinned commit, without file contents (--filter=blob:none), then
   check out just the paths we need (sparse checkout). The full RefactorBench repo
   has ~21k files across nine projects; we need two snapshots plus small text files.
2. Verify the git tree hashes recorded in tasks.toml. Git hashes are content
   addresses, so a match means the files are byte-identical to what we pinned.
3. Copy each snapshot to snapshots/<repo>/, drop macOS .DS_Store files, and commit
   it with a fixed author and timestamp. Fixing those makes the commit SHA
   identical on every machine, so tasks.toml can record and check it. The harness
   later creates one git worktree per branch from this commit.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manifest  # noqa: E402

# Fixed identity/time for the snapshot commit -> reproducible commit SHA.
SNAPSHOT_ENV = {
    "GIT_AUTHOR_NAME": "cs238-benchmark",
    "GIT_AUTHOR_EMAIL": "cs238-benchmark@invalid",
    "GIT_COMMITTER_NAME": "cs238-benchmark",
    "GIT_COMMITTER_EMAIL": "cs238-benchmark@invalid",
    "GIT_AUTHOR_DATE": "2025-07-10T00:00:00+00:00",
    "GIT_COMMITTER_DATE": "2025-07-10T00:00:00+00:00",
}


def git(*args: str, cwd: Path | None = None, env: dict | None = None) -> str:
    full_env = {**os.environ, **(env or {})}
    out = subprocess.run(["git", *args], cwd=cwd, env=full_env, check=True,
                         capture_output=True, text=True)
    return out.stdout.strip()


def sparse_paths(data: dict) -> list[str]:
    """Snapshots, checkers, and all three prompt variants for our two repos."""
    paths = []
    for repo in data["repos"].values():
        pd = repo["problem_dir"]
        paths += [f"/{repo['snapshot']}/", f"/tests/{pd}/"]
        paths += [f"/problems/{v}_problems/{pd}/" for v in ("base", "descriptive", "lazy")]
    return paths


def fetch_refactorbench(data: dict) -> Path:
    dest = manifest.refactorbench_dir()
    commit = data["source"]["commit"]
    if not (dest / ".git").exists():
        dest.mkdir(parents=True, exist_ok=True)
        git("init", "-q", cwd=dest)
        git("remote", "add", "origin", data["source"]["url"], cwd=dest)
    # GitHub serves a commit by SHA, so this works even if main moves later.
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit, cwd=dest)
    git("sparse-checkout", "set", "--no-cone", *sparse_paths(data), cwd=dest)
    git("-c", "advice.detachedHead=false", "checkout", "-q", "--detach", commit, cwd=dest)
    return dest


def verify_trees(data: dict, rb: Path) -> None:
    commit = data["source"]["commit"]
    for path, expected in data["source"]["trees"].items():
        actual = git("rev-parse", f"{commit}:{path}", cwd=rb)
        if actual != expected:
            sys.exit(f"tree hash mismatch for {path}: expected {expected}, got {actual}")
        print(f"ok   {path}  {actual[:12]}")


def materialize_snapshot(repo: str, cfg: dict, rb: Path, commit: str) -> str:
    """Copy one snapshot into its own git repo; return the commit SHA."""
    dest = manifest.snapshot_dir(repo)
    if dest.exists():
        shutil.rmtree(dest)  # always rebuild from the verified checkout
    shutil.copytree(rb / cfg["snapshot"], dest, symlinks=True,  # keep symlinks as symlinks
                    ignore=shutil.ignore_patterns(".DS_Store"))
    git("init", "-q", "-b", "main", cwd=dest)
    git("add", "-A", cwd=dest)
    git("-c", "commit.gpgsign=false", "commit", "-q", "-m",
        f"RefactorBench {cfg['snapshot']} @ {commit[:12]}",
        cwd=dest, env=SNAPSHOT_ENV)
    return git("rev-parse", "HEAD", cwd=dest)


def main() -> None:
    data = manifest.load()
    rb = fetch_refactorbench(data)
    verify_trees(data, rb)
    for repo, cfg in data["repos"].items():
        sha = materialize_snapshot(repo, cfg, rb, data["source"]["commit"])
        expected = cfg.get("base_commit")
        if expected and expected != sha:
            sys.exit(f"snapshot commit mismatch for {repo}: expected {expected}, got {sha}")
        status = "ok  " if expected else "NEW "
        print(f"{status} snapshot {repo}: {sha}  ({manifest.snapshot_dir(repo)})")
    # Every task's prompt and checker must exist in the checkout.
    for t in data["task_objs"]:
        for p in (t.checker, t.problem_path("base")):
            if not (rb / p).is_file():
                sys.exit(f"missing file for {t.id}: {p}")
    print(f"ok   {len(data['task_objs'])} tasks: prompts and checkers present")


if __name__ == "__main__":
    main()
