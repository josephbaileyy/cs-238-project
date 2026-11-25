"""Checkpointed files: a bare git repo outside the sandbox (issue #6).

Restore semantics (recorded in every run manifest):
- A checkpoint's files are *everything* in /workspace except `.git/`, ignored files
  included. The repos' .gitignore files list names like t.py and toy.py that agents
  use for scratch scripts; skipping those would make a rollback silently drop files.
- Each workspace also has its own private `.git/` with exactly one commit, the
  original snapshot, so the agent can use `git diff` / `git status` as usual. That
  inner repo is not checkpointed: on restore it is recreated at the original commit.
  The prompt asks the agent not to commit or stash, and `inner_git_state()` records
  whether it did, so a violation is visible in the data rather than silent.
- The store lives outside the sandbox, so no branch can see another branch's
  checkpoints, and the agent cannot see the store at all.

All git calls ignore the user's global/system git config, so results don't depend
on whoever runs the harness (no global excludes file, no hooks, no signing).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

# Fixed identity/time: checkpoint commit SHAs then depend only on content and parent.
GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "cs238-harness", "GIT_AUTHOR_EMAIL": "harness@invalid",
    "GIT_COMMITTER_NAME": "cs238-harness", "GIT_COMMITTER_EMAIL": "harness@invalid",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00+00:00",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00+00:00",
}


def git(*args: str, cwd: Path | None = None, env: dict | None = None,
        stdout_bytes: bool = False) -> str | bytes:
    proc = subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV, **(env or {})},
                          check=True, capture_output=True, text=not stdout_bytes,
                          errors=None if stdout_bytes else "replace")   # diffs can hold binary bytes
    return proc.stdout if stdout_bytes else proc.stdout.strip()


class CheckpointStore:
    def __init__(self, path: Path, snapshot_repo: Path, base_commit: str):
        self.path = path
        self.snapshot_repo = snapshot_repo
        self.base_commit = base_commit
        if not (path / "HEAD").exists():
            path.mkdir(parents=True, exist_ok=True)
            git("init", "-q", "--bare", str(path))
            git("fetch", "-q", str(snapshot_repo), base_commit, cwd=path)
        git("cat-file", "-e", f"{base_commit}^{{commit}}", cwd=path)  # base must be present

    # --- workspaces -------------------------------------------------------

    def new_workspace(self, dest: Path) -> Path:
        """A fresh working copy of the original snapshot with its own one-commit .git."""
        if dest.exists():
            shutil.rmtree(dest)
        git("clone", "-q", "--no-hardlinks", "--single-branch", str(self.snapshot_repo), str(dest))
        git("remote", "remove", "origin", cwd=dest)  # the host path means nothing inside the sandbox
        if git("rev-parse", "HEAD", cwd=dest) != self.base_commit:
            raise RuntimeError("snapshot repo HEAD is not the pinned base commit; rerun benchmark/fetch.py")
        return dest

    def restore(self, commit: str, dest: Path) -> Path:
        """New workspace whose files are exactly the checkpoint's (plus a fresh inner .git)."""
        self.new_workspace(dest)
        for child in dest.iterdir():
            if child.name != ".git":
                shutil.rmtree(child) if child.is_dir() and not child.is_symlink() else child.unlink()
        self.export(commit, dest)
        return dest

    def export(self, commit: str, dest: Path) -> Path:
        """Write a checkpoint's files into dest (no .git). Used by restore and grading."""
        dest.mkdir(parents=True, exist_ok=True)
        archive = git("archive", "--format=tar", commit, cwd=self.path, stdout_bytes=True)
        with tempfile.TemporaryFile() as f:
            f.write(archive)
            f.seek(0)
            with tarfile.open(fileobj=f) as tar:
                tar.extractall(dest, filter="tar")  # 'tar' filter keeps modes and symlinks, blocks escapes
        return dest

    # --- checkpoints ------------------------------------------------------

    def snapshot(self, workspace: Path, parent: str | None, message: str, ref: str | None = None) -> str:
        """Commit the workspace's files (everything but .git) and return the commit SHA."""
        with tempfile.TemporaryDirectory() as tmp:
            env = {"GIT_DIR": str(self.path), "GIT_WORK_TREE": str(workspace),
                   "GIT_INDEX_FILE": str(Path(tmp) / "index")}
            git("add", "--all", "--force", ".", cwd=workspace, env=env)  # --force: include ignored files
            tree = git("write-tree", cwd=workspace, env=env)
        commit = git("commit-tree", tree, "-p", parent or self.base_commit, "-m", message, cwd=self.path)
        if ref:
            git("update-ref", ref, commit, cwd=self.path)  # keeps the commit reachable
        return commit

    def diff(self, a: str, b: str) -> str:
        return git("diff", "--no-color", a, b, cwd=self.path)

    def changed_files(self, a: str, b: str) -> list[str]:
        out = git("diff", "--name-only", a, b, cwd=self.path)
        return out.splitlines() if out else []

    def inner_git_state(self, workspace: Path) -> dict:
        """Did the agent move the inner repo's HEAD or stash anything? (Should be no.)"""
        head = git("rev-parse", "HEAD", cwd=workspace)
        stashes = git("stash", "list", cwd=workspace)
        return {"head_is_base": head == self.base_commit, "stash_empty": stashes == ""}
