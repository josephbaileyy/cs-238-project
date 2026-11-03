"""Run the agent's shell commands inside a bubblewrap sandbox (issue #6).

This is a mini-SWE-agent `Environment` (execute / get_template_vars / serialize).
We write our own instead of using mini-SWE-agent's LocalEnvironment, because that
one runs each command with the *parent's* full environment (os.environ | env):
the API key, proxy variables and tokens would all reach the agent's shell.

What the agent sees inside the sandbox:
- /workspace     the branch's working copy, read-write. It is always mounted at the
                 same path, so paths in the message history stay valid when a
                 checkpoint is restored into a different directory on the host.
- the repo venv  read-only, at its host path (venvs store absolute paths)
- /usr, /bin, /lib*, /etc   read-only system files, so bash, git, sed and grep work
- /tmp, $HOME    empty tmpfs, discarded after every command
Nothing else: no network (--unshare-all), no RefactorBench checkout, no checker,
no checkpoint store, no other branch.

The agent gets a real shell, so `rm` and friends just work. The Mohammed probe's CLI
permission layer blocked a legitimate `rm`; the sandbox boundary is what limits
the agent here, not a list of allowed commands.

Linux only (bubblewrap). Each command runs in a fresh process, as in
mini-SWE-agent, so no shell state carries between steps: the files in /workspace
are the whole environment state, which is what makes checkpoints complete.
"""

from __future__ import annotations

import os
import platform
import shutil
import signal
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from minisweagent.exceptions import Submitted

WORKSPACE = "/workspace"
SANDBOX_HOME = "/tmp/home"
SUBMIT_MARKER = "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"  # mini-SWE-agent's submit protocol
SYSTEM_RO_BINDS = ("/usr", "/bin", "/lib", "/lib64", "/etc")


def python_home_binds(venv: Path) -> list[tuple[Path, Path]]:
    """(host source, sandbox path) pairs for the base interpreter a venv points to.

    pyvenv.cfg's 'home' may go through a symlink (uv installs cpython-3.12 ->
    cpython-3.12.13). Mount the real directory at both the symlinked and the
    resolved path, so every path the venv records exists inside the sandbox.
    """
    for line in (venv / "pyvenv.cfg").read_text().splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "home":
            linked = Path(value.strip()).parent          # .../bin -> install root
            real = linked.resolve()
            return [(real, real)] + ([(real, linked)] if linked != real else [])
    raise ValueError(f"no 'home' in {venv / 'pyvenv.cfg'}")


@dataclass
class SandboxConfig:
    workspace: str               # host directory mounted at /workspace
    venv: str                    # host path of the repo's venv
    timeout: int = 120           # seconds per command
    extra_env: dict[str, str] = field(default_factory=dict)


class SandboxEnvironment:
    def __init__(self, *, workspace: Path, venv: Path, timeout: int = 120,
                 extra_env: dict[str, str] | None = None):
        if shutil.which("bwrap") is None:
            raise RuntimeError("bubblewrap (bwrap) is required: apt-get install bubblewrap")
        self.config = SandboxConfig(str(workspace), str(venv), timeout, dict(extra_env or {}))

    def env_vars(self) -> dict[str, str]:
        """The complete environment inside the sandbox (nothing is inherited)."""
        venv = self.config.venv
        return {
            "PATH": f"{venv}/bin:/usr/local/bin:/usr/bin:/bin",
            "HOME": SANDBOX_HOME,
            "TMPDIR": "/tmp",
            "LANG": "C.UTF-8",
            "PYTHONPATH": f"{WORKSPACE}/src",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONHASHSEED": "0",
            "VIRTUAL_ENV": venv,
            # Non-interactive tools, as in mini-SWE-agent's default config.
            "PAGER": "cat", "MANPAGER": "cat", "LESS": "-R", "GIT_PAGER": "cat",
            "PIP_PROGRESS_BAR": "off", "TQDM_DISABLE": "1",
            **self.config.extra_env,
        }

    def bwrap_args(self, cwd: str) -> list[str]:
        venv = Path(self.config.venv)
        args = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv"]
        for path in SYSTEM_RO_BINDS:
            if Path(path).exists():
                args += ["--ro-bind", path, path]
        args += ["--ro-bind", str(venv), str(venv)]
        for src, dest in python_home_binds(venv):
            args += ["--ro-bind", str(src), str(dest)]
        args += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
                 "--dir", SANDBOX_HOME,
                 "--bind", self.config.workspace, WORKSPACE,
                 "--chdir", cwd]
        for key, value in self.env_vars().items():
            args += ["--setenv", key, value]
        return args

    def execute(self, action: dict, cwd: str = "", *, timeout: int | None = None) -> dict[str, Any]:
        command = action.get("command", "")
        cmd = self.bwrap_args(cwd or WORKSPACE) + ["bash", "-c", command]
        try:
            stdout, returncode = _run(cmd, timeout or self.config.timeout)
            output = {"output": stdout, "returncode": returncode, "exception_info": ""}
        except subprocess.TimeoutExpired as e:
            output = {"output": e.output or "", "returncode": -1,
                      "exception_info": f"Command timed out after {e.timeout} s and was killed."}
        _check_submitted(output)
        return output

    def get_template_vars(self, **kwargs) -> dict[str, Any]:
        # mini-SWE-agent's prompt templates use the uname fields (system, release, ...).
        return {**platform.uname()._asdict(), "workspace": WORKSPACE, **kwargs}

    def serialize(self) -> dict:
        return {"info": {"config": {"environment": vars(self.config),
                                    "environment_type": f"{__name__}.SandboxEnvironment"}}}


def _run(cmd: list[str], timeout: int) -> tuple[str, int]:
    """subprocess.run that kills the whole process group on timeout."""
    proc = subprocess.Popen(cmd, text=True, encoding="utf-8", errors="replace",
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            start_new_session=True)
    try:
        stdout, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        stdout, _ = proc.communicate()
        raise subprocess.TimeoutExpired(cmd, timeout, output=stdout)
    return stdout, proc.returncode


def _check_submitted(output: dict) -> None:
    """Same rule as mini-SWE-agent: first output line is the marker and exit code 0."""
    lines = output.get("output", "").lstrip().splitlines(keepends=True)
    if lines and lines[0].strip() == SUBMIT_MARKER and output["returncode"] == 0:
        submission = "".join(lines[1:])
        raise Submitted({"role": "exit", "content": submission,
                         "extra": {"exit_status": "Submitted", "submission": submission}})
