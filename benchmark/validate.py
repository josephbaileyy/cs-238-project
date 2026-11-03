"""Validate the benchmark's tests against references, alternatives and mutants (issue #5).

Run with the harness venv (it grades through harness/grade.py, in the same sandbox and
with the same code paths a real run uses):

    ~/.cache/cs238/venvs/harness/bin/python benchmark/validate.py [--task ID ...] [--jobs 4]

For every task it builds these states as commits and grades each one:
  original      the unmodified snapshot
  reference     benchmark/references/<task>.patch
  alternatives  other correct solutions (tests.toml)
  mutants       wrong or incomplete edits (tests.toml)

Expectations (any violation is listed under "problems" and makes the exit code 1):
  original     fails the behavioral tests and both checkers
  reference    passes visible, behavioral and the fixed checker; passes the original
               checker too, except where an audit decision says it can't (EXPECTED_*)
  alternative  passes behavioral and the fixed checker (original checker: recorded)
  mutant       fails the behavioral tests (checkers: recorded, since a mutant the
               checker accepts is a false acceptance the checker alone would miss)

Writes benchmark/validation.json (or validation.partial.json with --task). AI-assisted (Claude).
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "benchmark"))
import harness  # noqa: E402,F401  (quiet mini-SWE-agent import settings)
import manifest  # noqa: E402
from harness import grade  # noqa: E402
from harness import store as hstore  # noqa: E402

# The reference follows the task text, so it fails the original checker here (audit decision A).
EXPECTED_ORIGINAL_CHECKER_FAILS = {"add-log-parameter-get-encoding-from-headers": "audit decision A"}


def build(store, base: str, ref: str, item: dict, workdir: Path) -> str:
    """Commit for one mutant/alternative spec (revert / replace / patch)."""
    if "patch" in item:
        return grade.commit_from_patch(store, manifest.BENCH_DIR / item["patch"], workdir, item["name"])
    ws = store.restore(ref, workdir)
    if "revert" in item:
        for rel in item["revert"]:
            try:
                original = hstore.git("show", f"{base}:{rel}", cwd=store.path, stdout_bytes=True)
                (ws / rel).write_bytes(original)
            except subprocess.CalledProcessError:   # file did not exist originally
                (ws / rel).unlink()
    elif "replace" in item:
        rel, old, new = item["replace"]
        text = (ws / rel).read_text()
        if text.count(old) != 1:
            raise ValueError(f"{item['name']}: replace target found {text.count(old)} times in {rel}")
        (ws / rel).write_text(text.replace(old, new))
    else:
        raise ValueError(f"unknown spec kind: {item}")
    commit = store.snapshot(ws, None, item["name"])
    return commit


def grade_state(store, commit: str, venv: Path, spec: dict, ref: str, with_visible: bool) -> dict:
    out = {"commit": commit}
    if with_visible:
        v = grade.visible(store, commit, venv, spec["visible"], timeout=1800, output_chars=1500,
                          deselect=spec["deselect"])
        out.update(visible_pass=v["all_passed"], visible_seconds=v["seconds"], visible_counts=v["counts"])
    h = grade.heldout(store, commit, venv, checker_original=spec["checker_original"],
                      checker_fixed=spec["checker_fixed"], behavioral_dir=spec["behavioral_dir"],
                      behavioral_file=spec["behavioral_file"], groups=spec["visible"], reference_commit=ref,
                      deselect=spec["deselect"])
    out.update(behavioral_pass=h["behavioral"]["all_passed"], behavioral_seconds=h["behavioral"]["seconds"],
               behavioral_failing=h["behavioral"]["failing"][:6],
               checker_original_pass=h["checker_original"]["all_passed"],
               checker_fixed_pass=h["checker_fixed"]["all_passed"],
               checker_fixed_is_original=h["checker_fixed_is_original"])
    return out


def validate_task(task) -> tuple[str, dict, list[str]]:
    spec = manifest.test_spec(task)
    venv = manifest.venv_dir(task.repo)
    base = manifest.load()["repos"][task.repo]["base_commit"]
    problems = []
    with tempfile.TemporaryDirectory(prefix=f"cs238-validate-{task.repo}-") as tmp:
        tmp = Path(tmp)
        store = hstore.CheckpointStore(tmp / "store.git", manifest.snapshot_dir(task.repo), base)
        ref = grade.commit_from_patch(store, spec["reference_patch"], tmp / "ref-ws", "reference")
        res = {"original": grade_state(store, base, venv, spec, ref, with_visible=True),
               "reference": grade_state(store, ref, venv, spec, ref, with_visible=True),
               "alternatives": {}, "mutants": {}}
        for kind in ("alternatives", "mutants"):
            for item in spec[kind]:
                c = build(store, base, ref, item, tmp / f"ws-{item['name']}")
                res[kind][item["name"]] = grade_state(store, c, venv, spec, ref, with_visible=(kind == "mutants"))

    o, r = res["original"], res["reference"]
    if o["behavioral_pass"]:
        problems.append("original passes the behavioral tests")
    if o["checker_original_pass"] or o["checker_fixed_pass"]:
        problems.append("original passes a checker")
    for key in ("visible_pass", "behavioral_pass", "checker_fixed_pass"):
        if not r[key]:
            problems.append(f"reference fails: {key.removesuffix('_pass')}")
    expect_orig = task.id not in EXPECTED_ORIGINAL_CHECKER_FAILS
    if r["checker_original_pass"] != expect_orig:
        problems.append(f"reference original-checker result {r['checker_original_pass']}, expected {expect_orig}")
    for name, a in res["alternatives"].items():
        if not (a["behavioral_pass"] and a["checker_fixed_pass"]):
            problems.append(f"alternative {name} rejected (behavioral={a['behavioral_pass']}, fixed={a['checker_fixed_pass']})")
    for name, m in res["mutants"].items():
        if m["behavioral_pass"]:
            problems.append(f"mutant {name} passes the behavioral tests")
    return task.id, res, [f"{task.id}: {p}" for p in problems]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", action="append")
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()
    tasks = [t for t in manifest.load()["task_objs"] if not args.task or t.id in args.task]
    t0 = time.monotonic()
    with ThreadPoolExecutor(args.jobs) as pool:
        done = list(pool.map(validate_task, tasks))
    results = {tid: res for tid, res, _ in done}
    problems = [p for _, _, ps in done for p in ps]

    mutants = [(tid, n, m) for tid, res in results.items() for n, m in res["mutants"].items()]
    alts = [(tid, n, a) for tid, res in results.items() for n, a in res["alternatives"].items()]
    summary = {
        "tasks": len(results),
        "references_pass_all": sum(r["reference"]["visible_pass"] and r["reference"]["behavioral_pass"]
                                   and r["reference"]["checker_fixed_pass"] for r in results.values()),
        "references_pass_original_checker": sum(r["reference"]["checker_original_pass"] for r in results.values()),
        "mutants": len(mutants),
        "mutants_rejected_by_behavioral": sum(not m["behavioral_pass"] for *_, m in mutants),
        "mutants_accepted_by_original_checker": sorted(f"{t}:{n}" for t, n, m in mutants if m["checker_original_pass"]),
        "mutants_accepted_by_fixed_checker": sorted(f"{t}:{n}" for t, n, m in mutants if m["checker_fixed_pass"]),
        "mutants_passing_visible": sorted(f"{t}:{n}" for t, n, m in mutants if m.get("visible_pass")),
        "alternatives": len(alts),
        "alternatives_accepted_by_fixed_checker": sum(a["checker_fixed_pass"] and a["behavioral_pass"] for *_, a in alts),
        "alternatives_rejected_by_original_checker": sorted(f"{t}:{n}" for t, n, a in alts if not a["checker_original_pass"]),
        "seconds": round(time.monotonic() - t0, 1),
    }
    code = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "benchmark", "harness"], cwd=REPO_ROOT,
                                capture_output=True, text=True).stdout.strip())
    report = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "code_commit": code, "code_dirty": dirty,
              "machine": {"platform": platform.platform(), "python": platform.python_version()},
              "summary": summary, "problems": problems, "tasks": results}
    out = manifest.BENCH_DIR / ("validation.json" if not args.task else "validation.partial.json")
    out.write_text(json.dumps(report, indent=1) + "\n")

    print(f"{'task':45} {'vis(s)':>7} {'held(s)':>7}  ref  orig-chk  mutants caught/total")
    for tid, res in results.items():
        r = res["reference"]
        caught = sum(not m["behavioral_pass"] for m in res["mutants"].values())
        print(f"{tid:45} {r['visible_seconds']:7.1f} {r['behavioral_seconds']:7.1f}  "
              f"{'ok' if r['behavioral_pass'] and r['visible_pass'] and r['checker_fixed_pass'] else 'FAIL':4} "
              f"{'pass' if r['checker_original_pass'] else 'fail':8}  {caught}/{len(res['mutants'])}")
    print(json.dumps(summary, indent=1))
    print("problems:" if problems else "no problems", *problems, sep="\n  ")
    print(f"wrote {out}")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
