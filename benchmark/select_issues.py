"""Apply the issue-task selection rule mechanically (Nov 12). AI-written (Claude Code).

    python benchmark/select_issues.py 2026_02.parquet 2026_03.parquet     # needs pandas + pyarrow

Prints every SWE-rebench task in the given monthly splits that meets the rule in
benchmark/issues.toml, marks the ones already selected, and lists the new ones with
their split. It only reads the parquet files; it changes nothing. The Nov 12 additions
to issues.toml are exactly the "new" list this prints.

Parquets: huggingface.co/datasets/nebius/SWE-rebench-leaderboard, data/2026_0{2,3}-*.parquet
"""

from __future__ import annotations

import hashlib
import re
import sys
import tomllib
from pathlib import Path

import pandas as pd

SELECTION = Path(__file__).resolve().parent / "issues.toml"

TEXT_EXT = (".py", ".pyi", ".md", ".rst", ".txt", ".toml", ".cfg", ".json", ".yaml", ".yml", ".ini")
NOT_PIP_ONLY = re.compile(r"docker|submodule|apt(-get)?\b|conda|brew|cargo|rustup|npm|yarn|make\b|cmake|gcc|g\+\+"
                          r"|maturin|go build|poetry install", re.I)
# "Light dependencies", made mechanical: no compiled builds, no ML frameworks, no
# network installers.
HEAVY = re.compile(r"meson|cython|ninja|no-build-isolation|torch|tensorflow|jax|grpcio|\[all\]|aqua ", re.I)
FAILED_INSTALL_REPOS = {"pyinfra-dev/pyinfra"}   # install failed validation Nov 10 (needs upstream git history)
DUPLICATES = {"pytest-dev__pyfakefs-1286"}        # same upstream PR as jmcgeheeiv__pyfakefs-1286


def install_cmds(r) -> str:
    ic = r["install_config"] or {}
    pre = ic.get("pre_install")
    return " && ".join(str(x) for x in [*(pre if pre is not None else []), ic.get("install") or ""])


def fix_size(patch: str) -> tuple[list[str], int]:
    files = re.findall(r"^diff --git a/(\S+) b/", patch, re.M)
    lines = sum(1 for ln in patch.splitlines()
                if ln[:1] in "+-" and not ln.startswith(("+++", "---")))
    return files, lines


def passes(r) -> bool:
    files, lines = fix_size(r["patch"])
    cmds = install_cmds(r)
    return (all(f.endswith(TEXT_EXT) for f in files) and any(f.endswith(".py") for f in files)
            and bool(re.search(r"\bpip\b|uv pip", cmds)) and not NOT_PIP_ONLY.search(cmds)
            and len(files) >= 2 and 20 <= lines <= 250 and 0 < len(r["FAIL_TO_PASS"]) <= 40)


def split_for(task_id: str) -> str:
    return "heldout" if int(hashlib.sha256(task_id.encode()).hexdigest(), 16) % 3 == 0 else "dev"


def main() -> None:
    df = pd.concat([pd.read_parquet(p) for p in sys.argv[1:]])
    with open(SELECTION, "rb") as f:
        current = {t["id"] for t in tomllib.load(f)["tasks"]}
    ok = df[[passes(r) for _, r in df.iterrows()]]
    new = [r for _, r in ok.sort_values("instance_id").iterrows()
           if r["instance_id"] not in current and not HEAVY.search(install_cmds(r))
           and r["repo"] not in FAILED_INSTALL_REPOS and r["instance_id"] not in DUPLICATES]
    print(f"{len(df)} tasks, {len(ok)} meet the base rule, {len(new)} new after the dependency filter")
    for r in new:
        print(f'  {{ id = "{r["instance_id"]}", split = "{split_for(r["instance_id"])}" }},')


if __name__ == "__main__":
    main()
