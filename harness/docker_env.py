"""Docker backend: SWE-bench Pro tasks in their own (native arm64) images.

AI-assisted (Claude). The bubblewrap backend (sandbox.py, store.py) needs a host
checkout and venv. SWE-bench Pro tasks come as Docker images with the repo at /app
and the toolchain installed, so here a "workspace" is a container instead:

- Container    one per branch (and one per grading run), from the task's image,
               `--network none` for the agent, removed when the branch ends.
- DockerEnvironment   mini-SWE-agent Environment: each command is a new
               `docker exec ... bash -c`, run in /app, with the image's environment
               plus a few non-interactive settings. The host environment (API key
               included) is never passed: `docker exec` only gets the -e flags below.
- DockerStore  checkpoints on the host, outside every container. A state is the
               set of changes to /app relative to the image ("overlay"), so a 6 GB
               node_modules tree is not copied at every checkpoint.

Restore semantics (also written into each run's manifest):
- Files: every regular file and symlink under /app (except .git) whose mtime or
  ctime is newer than the container's start, plus tracked files git reports as
  modified; tracked files git reports as deleted are deleted on restore. Not kept:
  anything under node_modules/ or __pycache__/, *.pyc, and untracked files over
  `max_file_bytes` (each skipped path is listed in the state's meta, so it is
  visible in the data). Deleting a file the image had but git ignores is not kept.
- History: the exact message list (as in the bubblewrap backend).
- Inner .git: the image's own (one sanitized commit); never checkpointed. Its HEAD
  and stash are checked as in store.inner_git_state.
- Outside /app: not kept. Within one branch the container persists, so files in
  /tmp or $HOME and background processes survive between steps; a restore starts
  from a fresh container. The prompt asks the agent to keep its work in /app.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import subprocess
import tarfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .sandbox import _check_submitted

APP = "/app"
LABEL = "cs238.harness"          # every container we start carries this label
BASE_STATE = "image"             # state id of the untouched image
EXEC_ENV = {"PAGER": "cat", "MANPAGER": "cat", "LESS": "-R", "GIT_PAGER": "cat",
            "PIP_PROGRESS_BAR": "off", "TQDM_DISABLE": "1"}

# Runs inside the container with the image's python3 (3.9+ in all 29 images).
# snap:    tar of the overlay on stdout; first member .cs238-meta.json
# restore: tar on stdin; deletes meta["deleted"], writes the rest with mtime = now
HELPER = r'''
import io, json, os, subprocess, sys, tarfile, time
APP = "/app"
PRUNE = {".git", "node_modules", "__pycache__"} | set(filter(None, os.environ.get("CS238_PRUNE", "").split(",")))
def git(*a):
    return subprocess.run(["git", *a], cwd=APP, capture_output=True).stdout.decode("utf-8", "replace")
def snap(epoch, max_bytes):
    changed, skipped = set(), []
    for root, dirs, files in os.walk(APP):
        dirs[:] = [d for d in dirs if d not in PRUNE or os.path.islink(os.path.join(root, d))]
        for name in files + [d for d in dirs if os.path.islink(os.path.join(root, d))]:
            p = os.path.join(root, name)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if max(st.st_mtime, st.st_ctime) > epoch and not name.endswith(".pyc"):
                changed.add(os.path.relpath(p, APP))
    tracked_mod = [l for l in git("diff", "--no-renames", "--name-only", "--diff-filter=AMT", "HEAD").splitlines() if l]
    # Deleted = in the image's commit but gone from disk (index changes such as `git rm --cached`
    # don't count: the file is still there).
    tracked = set(l for l in git("ls-tree", "-r", "-z", "--name-only", "HEAD").split("\0") if l)
    deleted = sorted(p for p in tracked if not os.path.lexists(os.path.join(APP, p)))
    changed |= set(p for p in tracked_mod if os.path.lexists(os.path.join(APP, p)))
    keep = []
    for rel in sorted(changed):
        p = os.path.join(APP, rel)
        if not os.path.islink(p) and os.path.getsize(p) > max_bytes and rel not in tracked:
            skipped.append({"path": rel, "bytes": os.path.getsize(p)})
        else:
            keep.append(rel)
    # Agent-visible diff (tracked + untracked, ignored files excluded), as `git diff` would show
    # after `git add -A`, built with a throwaway index so the real one is untouched.
    env = dict(os.environ, GIT_INDEX_FILE="/tmp/.cs238-index")
    subprocess.run(["git", "read-tree", "HEAD"], cwd=APP, env=env, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=APP, env=env, capture_output=True)
    diff = subprocess.run(["git", "diff", "--cached", "--no-color", "HEAD"], cwd=APP, env=env,
                          capture_output=True).stdout.decode("utf-8", "replace")
    os.remove("/tmp/.cs238-index") if os.path.exists("/tmp/.cs238-index") else None
    meta = json.dumps({"files": keep, "deleted": deleted, "skipped": skipped, "diff": diff}).encode()
    out = sys.stdout.buffer
    with tarfile.open(fileobj=out, mode="w|", format=tarfile.PAX_FORMAT) as tar:
        info = tarfile.TarInfo(".cs238-meta.json"); info.size = len(meta); info.mtime = 0
        tar.addfile(info, io.BytesIO(meta))
        for rel in keep:
            ti = tar.gettarinfo(os.path.join(APP, rel), arcname=rel)
            ti.mtime, ti.uid, ti.gid, ti.uname, ti.gname = 0, 0, 0, "", ""
            if ti.isreg():
                with open(os.path.join(APP, rel), "rb") as f:
                    tar.addfile(ti, f)
            else:
                tar.addfile(ti)
def _safe(rel):
    n = os.path.normpath(rel)
    if n.startswith("..") or os.path.isabs(n) or n.split(os.sep)[0] == ".git":
        raise SystemExit("unsafe path in state: " + rel)
    return os.path.join(APP, n)
def _clear(p):
    if os.path.islink(p) or os.path.isfile(p):
        os.remove(p)
    elif os.path.isdir(p):
        import shutil; shutil.rmtree(p)
def restore():
    data = sys.stdin.buffer.read()
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        meta = json.loads(tar.extractfile(".cs238-meta.json").read())
        for rel in meta["deleted"]:
            p = _safe(rel)
            if os.path.lexists(p):
                _clear(p)
        for m in tar.getmembers():
            if m.name == ".cs238-meta.json":
                continue
            p = _safe(m.name)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            if os.path.lexists(p) and not (m.isreg() and os.path.isfile(p) and not os.path.islink(p)):
                _clear(p)
            if m.issym():
                os.symlink(m.linkname, p)
            elif m.isreg():
                with open(p, "wb") as f:
                    f.write(tar.extractfile(m).read())
                os.chmod(p, m.mode & 0o7777)
            # mtime = now (default), so the next snapshot sees the file as changed
if sys.argv[1] == "snap":
    snap(float(sys.argv[2]), int(sys.argv[3]))
else:
    restore()
'''


def docker(*args: str, input: bytes | None = None, timeout: float | None = None,
           check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(["docker", *args], input=input, capture_output=True, timeout=timeout)
    if check and proc.returncode != 0:
        raise RuntimeError(f"docker {' '.join(args[:3])} failed ({proc.returncode}): "
                           f"{proc.stderr.decode('utf-8', 'replace')[-2000:]}")
    return proc


def _name(*parts: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]", "-", "-".join(["cs238", *parts]))[:120]


@dataclass
class Container:
    """A running container from a task image. `epoch` is its clock at start."""
    image: str
    name: str
    run_id: str
    network: str = "none"
    cpus: float = 2.0
    memory: str = "8g"
    volumes: dict[str, str] = field(default_factory=dict)   # named volume -> container path
    epoch: float = 0.0
    head: str = ""
    platform: str = ""   # e.g. "linux/amd64" for images with no arm64 build (DeepSWE)

    def start(self) -> "Container":
        docker("rm", "-f", self.name, check=False)
        args = ["run", "-d", "--name", self.name, "--label", f"{LABEL}=1", "--label", f"cs238.run={self.run_id}",
                "--network", self.network, "--cpus", str(self.cpus), "--memory", self.memory, "-w", APP]
        for vol, path in self.volumes.items():
            args += ["-v", f"{vol}:{path}"]
        if self.platform:
            args += ["--platform", self.platform]
        docker(*args, "--entrypoint", "", self.image, "tail", "-f", "/dev/null")
        out = self.sh("python3 -c 'import time; print(repr(time.time()))'; git -C /app rev-parse HEAD")
        epoch, self.head = out.split()[:2]
        self.epoch = float(epoch)
        time.sleep(0.05)   # files written from here on are strictly newer than epoch
        return self

    def sh(self, script: str, *, input: bytes | None = None, timeout: float = 600, check: bool = True,
           env: dict[str, str] | None = None) -> str:
        args = ["exec", *(["-i"] if input is not None else []), "-w", APP]
        for k, v in (env or {}).items():
            args += ["-e", f"{k}={v}"]
        proc = docker(*args, self.name, "bash", "-c", script, input=input, timeout=timeout, check=check)
        return proc.stdout.decode("utf-8", "replace")

    def remove(self) -> None:
        docker("rm", "-f", self.name, check=False)

    def uname(self) -> dict[str, str]:
        s, r, v, m = self.sh("uname -s; uname -r; uname -v; uname -m").splitlines()[:4]
        return {"system": s, "release": r, "version": v, "machine": m, "node": self.name}


def remove_run_containers(run_id: str | None = None) -> None:
    """Remove containers this harness started (only ones carrying our label)."""
    flt = f"label=cs238.run={run_id}" if run_id else f"label={LABEL}=1"
    ids = docker("ps", "-aq", "--filter", flt).stdout.decode().split()
    if ids:
        docker("rm", "-f", *ids, check=False)


class DockerEnvironment:
    """mini-SWE-agent Environment over `docker exec` (see the module docstring)."""

    def __init__(self, container: Container, *, timeout: int = 120):
        self.container = container
        self.timeout = timeout
        self._uname: dict | None = None
        self.config = {"image": container.image, "container": container.name, "timeout": timeout,
                       "network": container.network, "cwd": APP, "env": EXEC_ENV}

    def execute(self, action: dict, cwd: str = "", *, timeout: int | None = None) -> dict[str, Any]:
        command = action.get("command", "")
        t = timeout or self.timeout
        args = ["docker", "exec", "-w", cwd or APP]
        for k, v in EXEC_ENV.items():
            args += ["-e", f"{k}={v}"]
        # `timeout -s KILL` ends the command inside the container; the host-side limit is a backstop.
        args += [self.container.name, "timeout", "-s", "KILL", str(t), "bash", "-c", "exec 2>&1\n" + command]
        t0 = time.monotonic()
        try:
            proc = subprocess.run(args, capture_output=True, timeout=t + 30)
            out = proc.stdout.decode("utf-8", "replace")
            timed_out = proc.returncode == 137 and time.monotonic() - t0 >= t - 1
            output = {"output": out, "returncode": -1 if timed_out else proc.returncode,
                      "exception_info": f"Command timed out after {t} s and was killed." if timed_out else ""}
        except subprocess.TimeoutExpired as e:
            output = {"output": (e.output or b"").decode("utf-8", "replace"), "returncode": -1,
                      "exception_info": f"Command timed out after {t} s and was killed."}
        _check_submitted(output)
        return output

    def get_template_vars(self, **kwargs) -> dict[str, Any]:
        if self._uname is None:
            self._uname = self.container.uname()
        return {**self._uname, "workspace": APP, **kwargs}

    def serialize(self) -> dict:
        return {"info": {"config": {"environment": self.config,
                                    "environment_type": f"{__name__}.DockerEnvironment"}}}


class TemplateEnvironment(DockerEnvironment):
    """Renders prompts only (the runner's template agent); never runs commands."""

    def __init__(self, uname: dict):
        self._uname, self.timeout = uname, 0
        self.config = {"template_only": True}

    def execute(self, action, cwd="", *, timeout=None):
        raise RuntimeError("the template agent never executes commands")


class DockerStore:
    """Checkpoints as overlay tarballs on the host (see the module docstring).

    Same interface the runner uses on store.CheckpointStore, with containers in place
    of workspace directories: new_workspace / restore return a started Container,
    snapshot / inner_git_state take one. State ids are content hashes (sha256 of
    the tarball), BASE_STATE for the untouched image.
    """

    def __init__(self, path: Path, image: str, *, run_id: str, max_file_bytes: int = 5_000_000,
                 cpus: float = 2.0, memory: str = "8g", platform: str = "", prune: tuple[str, ...] = ()):
        self.path, self.image, self.run_id = path, image, run_id
        # prune: extra directory names left out of checkpoints, like node_modules (e.g. Rust's target/)
        self.platform, self.prune = platform, tuple(prune)
        self.base_commit = BASE_STATE
        self.max_file_bytes, self.cpus, self.memory = max_file_bytes, cpus, memory
        (path / "states").mkdir(parents=True, exist_ok=True)
        (path / "refs").mkdir(parents=True, exist_ok=True)

    # --- containers ---------------------------------------------------------

    def container(self, label: str, *, network: str = "none", volumes: dict | None = None) -> Container:
        name = _name(self.run_id[-40:], label, uuid.uuid4().hex[:6])
        return Container(self.image, name, self.run_id, network=network, cpus=self.cpus,
                         memory=self.memory, volumes=dict(volumes or {}), platform=self.platform).start()

    def new_workspace(self, dest: Path) -> Container:
        return self.container(Path(dest).name)

    def restore(self, state: str, dest: Path | str, **kw) -> Container:
        c = self.container(Path(dest).name, **kw)
        try:
            self.apply(state, c)
        except Exception:
            c.remove()
            raise
        return c

    def apply(self, state: str, c: Container) -> None:
        if state != BASE_STATE:
            proc = docker("exec", "-i", "-w", APP, c.name, "python3", "-c", HELPER, "restore",
                          input=self.tar(state), timeout=1200, check=False)
            if proc.returncode != 0:
                raise RuntimeError(f"restore of {state} into {c.name} failed: "
                                   f"{proc.stderr.decode('utf-8', 'replace')[-1000:]}")

    # --- states ---------------------------------------------------------------

    def tar(self, state: str) -> bytes:
        return (self.path / "states" / f"{state}.tar").read_bytes()

    def meta(self, state: str) -> dict:
        if state == BASE_STATE:
            return {"files": [], "deleted": [], "skipped": [], "diff": ""}
        return json.loads((self.path / "states" / f"{state}.json").read_text())

    def snapshot(self, c: Container, parent: str | None, message: str, ref: str | None = None) -> str:
        proc = docker("exec", "-w", APP, "-e", "CS238_PRUNE=" + ",".join(self.prune), c.name,
                      "python3", "-c", HELPER, "snap", repr(c.epoch),
                      str(self.max_file_bytes), timeout=1800)
        data = proc.stdout
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            meta = json.loads(tar.extractfile(".cs238-meta.json").read())
        if not meta["files"] and not meta["deleted"]:
            state = BASE_STATE
        else:
            state = hashlib.sha256(data).hexdigest()[:20]
            (self.path / "states" / f"{state}.tar").write_bytes(data)
            meta.update(parent=parent, message=message)
            (self.path / "states" / f"{state}.json").write_text(json.dumps(meta))
        if ref:
            r = self.path / "refs" / (ref.replace("/", "__") + ".json")
            r.write_text(json.dumps({"ref": ref, "state": state, "parent": parent, "message": message}))
        return state

    def diff(self, a: str, b: str) -> str:
        """Agent-visible diff from a to b. Only a = BASE_STATE is needed (reset_context)."""
        if a != BASE_STATE:
            raise NotImplementedError("diffs are recorded against the image only")
        return self.meta(b)["diff"]

    def changed_files(self, a: str, b: str) -> list[str]:
        if a != BASE_STATE:
            raise NotImplementedError("diffs are recorded against the image only")
        m = self.meta(b)
        return sorted(set(m["files"]) | set(m["deleted"]))

    def inner_git_state(self, c: Container) -> dict:
        out = c.sh("git rev-parse HEAD; echo ---; git stash list", check=False)
        head, _, stash = out.partition("---")
        return {"head_is_base": head.strip() == c.head, "stash_empty": stash.strip() == ""}

