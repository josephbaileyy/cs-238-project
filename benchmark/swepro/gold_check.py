"""Grade the reference fix through the harness's own Docker pipeline. No model calls.
AI-assisted (Claude), Nov 28.

For each task: the untouched repo and the repo with solution/gold_patch.diff applied are
both graded with the same held-out and visible grading the runs use (harness/swepro.py).
The reference fix must pass held-out and the untouched repo must fail it; otherwise a
failed branch could be the environment's fault rather than the agent's.

    python -m benchmark.swepro.gold_check --split dev --out results/swepro/gold_check.json
"""

from __future__ import annotations

import argparse
import json
import tempfile
import uuid
from pathlib import Path

from harness.docker_env import BASE_STATE, DockerStore, docker, remove_run_containers
from harness import swepro


def check(task: swepro.SweProTask, timeout: int) -> dict:
    run_id = f"goldcheck-{uuid.uuid4().hex[:8]}"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            store = DockerStore(Path(tmp) / "states", task.image, run_id=run_id)
            c = store.new_workspace("gold")
            docker("cp", str(task.dir / "solution" / "gold_patch.diff"), f"{c.name}:/tmp/gold.diff")
            c.sh("git apply --whitespace=nowarn /tmp/gold.diff")
            gold = store.snapshot(c, None, "gold")
            c.remove()
            tests = swepro.visible_tests(store, task)
            out = {}
            for name, state in (("original", BASE_STATE), ("gold", gold)):
                h = swepro.heldout(store, state, task, timeout=timeout)
                v = swepro.visible(store, state, task, tests, timeout=1800, output_chars=2000)
                out[name] = {"heldout": {k: h.get(k) for k in ("all_passed", "reward", "exit_code", "timed_out",
                                                               "fail_to_pass", "pass_to_pass", "missing", "seconds")},
                             "visible": {k: v.get(k) for k in ("all_passed", "counts", "exit_code", "timed_out",
                                                               "collected")}}
            out["ok"] = bool(out["gold"]["heldout"]["all_passed"]) and not out["original"]["heldout"]["all_passed"]
            out["visible_tests"] = len(tests)
            return out
    finally:
        remove_run_containers(run_id)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--tasks", nargs="*")
    ap.add_argument("--timeout", type=int, default=3000)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    res = json.loads(args.out.read_text()) if args.out.exists() else {}
    for t in swepro.load_tasks(args.split):
        if (args.tasks and t.id not in args.tasks) or t.id in res:
            continue
        try:
            res[t.id] = check(t, args.timeout)
        except Exception as e:   # record and go on
            res[t.id] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:500]}
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(res, indent=1))
        r = res[t.id]
        print(t.id, "OK" if r["ok"] else "PROBLEM", r.get("error") or
              f'gold {r["gold"]["heldout"]["fail_to_pass"]} {r["gold"]["heldout"]["pass_to_pass"]} '
              f'visible gold={r["gold"]["visible"]["all_passed"]} orig={r["original"]["visible"]["all_passed"]}',
              flush=True)


if __name__ == "__main__":
    main()
