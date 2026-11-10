"""Build and check the combined tasks' reference solutions (benchmark/combined.toml).

    ~/.cache/cs238/venvs/harness/bin/python benchmark/build_combined.py

For each combined task:
  1. apply the component reference patches in order to the snapshot (with `patch`,
     since later patches can be offset by earlier ones), and save the result as one
     patch: benchmark/references/combined/<id>.patch
  2. grade the combined reference against every component's held-out tests and the
     original snapshot likewise. Expect: reference passes behavioral + fixed checker
     for every component; the original fails every component.

Writes benchmark/combined_validation.json; exit code 1 if any expectation fails.
AI-assisted (Claude).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "benchmark"))
import harness  # noqa: E402,F401
import manifest  # noqa: E402
from harness import grade  # noqa: E402
from harness import store as hstore  # noqa: E402
from validate import EXPECTED_ORIGINAL_CHECKER_FAILS, grade_state  # noqa: E402


def build_patch(task, out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp) / "ws"
        subprocess.run(["git", "clone", "-q", str(manifest.snapshot_dir(task.repo)), str(ws)], check=True)
        for comp in task.components:
            patch = manifest.test_spec(comp)["reference_patch"]
            p = subprocess.run(["patch", "-p1", "--forward", "--no-backup-if-mismatch", "-i", str(patch)],
                               cwd=ws, capture_output=True, text=True)
            if p.returncode:
                raise SystemExit(f"{task.id}: {comp.id} does not apply after the earlier parts:\n{p.stdout}")
        subprocess.run(["git", "add", "-A"], cwd=ws, check=True)
        diff = subprocess.run(["git", "diff", "--cached", "--binary"], cwd=ws, check=True,
                              capture_output=True, text=True).stdout
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(diff)


def check(task) -> tuple[dict, list[str]]:
    venv = manifest.venv_dir(task.repo)
    base = manifest.load()["repos"][task.repo]["base_commit"]
    problems, res = [], {"reference": {}, "original": {}}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        store = hstore.CheckpointStore(tmp / "store.git", manifest.snapshot_dir(task.repo), base)
        ref = grade.commit_from_patch(store, manifest.combined_reference_patch(task.id), tmp / "ws", "reference")
        for comp in task.components:
            spec = manifest.test_spec(comp)
            r = grade_state(store, ref, venv, spec, ref, with_visible=True)
            o = grade_state(store, base, venv, spec, ref, with_visible=False)
            res["reference"][comp.id] = r
            res["original"][comp.id] = o
            for key in ("visible_pass", "behavioral_pass", "checker_fixed_pass"):
                if not r[key]:
                    problems.append(f"{task.id}: reference fails {comp.id} {key}")
            if r["checker_original_pass"] != (comp.id not in EXPECTED_ORIGINAL_CHECKER_FAILS):
                problems.append(f"{task.id}: unexpected original-checker result for {comp.id}")
            if o["behavioral_pass"] or o["checker_fixed_pass"]:
                problems.append(f"{task.id}: original passes {comp.id}")
    return res, problems


def main() -> None:
    out, problems = {}, []
    for task in manifest.load_combined():
        build_patch(task, manifest.combined_reference_patch(task.id))
        res, p = check(task)
        out[task.id] = {"components": [c.id for c in task.components], **res}
        problems += p
        print(f"{task.id}: {'ok' if not p else '; '.join(p)}", flush=True)
    (manifest.BENCH_DIR / "combined_validation.json").write_text(
        json.dumps({"tasks": out, "problems": problems}, indent=1, default=str) + "\n")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
