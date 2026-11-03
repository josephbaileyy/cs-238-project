"""The environment variables every test run (and later every agent command) gets.

We start from an empty environment and add only what is needed, instead of
inheriting the caller's. Reasons:
- Proxy and CA variables (HTTPS_PROXY, NO_PROXY, REQUESTS_CA_BUNDLE, ...) change
  the behaviour of requests' own proxy tests, which are exactly the code paths two
  of our tasks edit (resolve_proxies, select_proxy). Cloud workspaces set them.
- requests reads ~/.netrc for auth, so HOME points at an empty temporary directory.
- Tokens and keys in the caller's environment must not reach agent commands.
- The same allowlist on every machine makes baseline results comparable.
"""

from __future__ import annotations

import os
from pathlib import Path

PASSTHROUGH = ("LANG", "LC_ALL", "TZ")
SYSTEM_PATH = "/usr/local/bin:/usr/bin:/bin"


def minimal_env(worktree: Path, venv: Path, home: Path) -> dict[str, str]:
    env = {k: os.environ[k] for k in PASSTHROUGH if k in os.environ}
    env.update(
        PATH=f"{venv / 'bin'}:{SYSTEM_PATH}",
        HOME=str(home),
        TMPDIR=str(home),
        PYTHONPATH=str(worktree / "src"),   # import the worktree's code, not an installed copy
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONHASHSEED="0",
    )
    env.setdefault("LANG", "C.UTF-8")
    return env
