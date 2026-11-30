"""Tests for the #8 stage driver and report. Fake model only: no network, no spend."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "benchmark"))
import harness  # noqa: E402,F401
import manifest  # noqa: E402
from harness import config as hconfig, pilot, pilot_report  # noqa: E402

needs_env = pytest.mark.skipif(not (manifest.snapshot_dir("flask") / ".git").exists(),
                               reason="run benchmark/fetch.py and setup_env.py first")


def test_real_runs_refused_without_key_caps_and_approval(monkeypatch):
    cfg = hconfig.load()
    cfg["budget"].update(max_calls=0, max_total_calls=0)    # the caps were 0 until the key arrived
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="approved-plan not given.*not set.*caps"):
        pilot.check_real_run_allowed(cfg, approved=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-used")
    with pytest.raises(SystemExit, match="caps in harness/config/pilot.toml are still 0"):
        pilot.check_real_run_allowed(cfg, approved=True)


def test_gates(tmp_path):
    with pytest.raises(SystemExit, match="stage1 needs runs/stage0/REPORT.md"):
        pilot.check_gate("stage1", tmp_path, None)
    (tmp_path / "stage0").mkdir()
    (tmp_path / "stage0" / "REPORT.md").write_text("x")
    pilot.check_gate("stage1", tmp_path, None)
    with pytest.raises(SystemExit, match="stage2 needs runs/stage1/REPORT.md"):
        pilot.check_gate("stage2", tmp_path, "base")
    (tmp_path / "stage1").mkdir()
    (tmp_path / "stage1" / "REPORT.md").write_text("x")
    with pytest.raises(SystemExit, match="--variant"):
        pilot.check_gate("stage2", tmp_path, None)
    pilot.check_gate("stage2", tmp_path, "lazy_names")
    with pytest.raises(SystemExit, match="stage2-issues needs runs/probe-issues/REPORT.md"):
        pilot.check_gate("stage2-issues", tmp_path, None)
    (tmp_path / "probe-issues").mkdir()
    (tmp_path / "probe-issues" / "REPORT.md").write_text("x")
    pilot.check_gate("stage2-issues", tmp_path, None)
    with pytest.raises(SystemExit, match="stage2-restart-full needs runs/stage2-issues/REPORT.md"):
        pilot.check_gate("stage2-restart-full", tmp_path, None)


def test_restart_full_jobs_are_the_finished_stage2_issues_runs_without_the_arm():
    runs = REPO / "runs" / "stage2-issues"
    # the 10 runs from before the arm existed (the 14 later ones ran with it)
    done = {d.name.removeprefix("stage2-issues-") for d in runs.iterdir() if (d / "summary.json").exists()
            and json.loads((d / "summary.json").read_text())["status"] == "complete"
            and "restart_full" not in json.loads((d / "manifest.json").read_text()).get("extra_arms", [])}
    jobs = pilot.jobs("stage2-restart-full", variant=None, repeats=3, task_ids=None)
    assert {j["task"].id for j in jobs} == done and len(done) == 10
    assert all(j["checkpoints_from"] == runs / f"stage2-issues-{j['task'].id}" for j in jobs)
    assert all(j["run_id"] == f"stage2-restart-full-{j['task'].id}" for j in jobs)


def test_stage2_issues_jobs_skip_excluded_and_unvalidated_tasks():
    import issues
    sel = {s["id"]: s for s in issues.selection()}
    lock = json.loads(issues.BUILD_LOCK.read_text())
    jobs = pilot.jobs("stage2-issues", variant=None, repeats=3, task_ids=None)
    ids = {j["task"].id for j in jobs}
    assert ids == {i for i, s in sel.items()
                   if s["split"] == "dev" and not s.get("exclude") and lock.get(i, {}).get("valid")}
    assert "pallets__click-3239" in ids                                  # real failure: kept
    assert not ids & {"pyjanitor-devs__pyjanitor-1593", "pallets-eco__wtforms-892_interface"}
    assert all(not j["base_only"] and j["variant"] == "base" for j in jobs)
    assert len({j["run_id"] for j in jobs}) == len(jobs)


def test_job_lists_match_the_plan():
    dev = json.loads((manifest.BENCH_DIR / "split.json").read_text())["dev"]
    s0 = pilot.jobs("stage0", variant=None, repeats=3, task_ids=None)
    assert [j["checkpoints"] for j in s0] == [[1], None] and all(j["base_only"] for j in s0)
    s1 = pilot.jobs("stage1", variant=None, repeats=3, task_ids=None)
    assert len(s1) == 60 and {j["task"].id for j in s1} == set(dev) and all(j["base_only"] for j in s1)
    assert {j["variant"] for j in s1} == {"base", "lazy_names"}
    s2 = pilot.jobs("stage2", variant="lazy_names", repeats=3, task_ids=None)
    assert len(s2) == 10 and not any(j["base_only"] for j in s2) and {j["variant"] for j in s2} == {"lazy_names"}
    assert len({j["run_id"] for j in s0 + s1 + s2}) == 72              # run ids are unique


def test_report_counts_calls_over_the_tier_limit(tmp_path):
    cfg = hconfig.load()
    run = tmp_path / "stage1" / "r1"
    run.mkdir(parents=True)
    (run / "manifest.json").write_text(json.dumps({"run_id": "r1", "task_id": "t", "prompt_variant": "base",
                                                    "schedule": {"checkpoints": [10, 20]},
                                                    "config": {"worker": {"model": "anthropic/claude-haiku-5-5"}}}))
    entries = [dict(branch="base", step=i, input=0, cache_write=1000, cache_read=p - 1000, output=500,
                    cache_write_1h=0, prompt_tokens=p, cost_usd=c)
               for i, (p, c) in enumerate([(50_000, 0.001), (99_000, 0.001), (120_000, 0.006), (130_000, 0.002)], 1)]
    (run / "ledger.jsonl").write_text("".join(json.dumps(e) + "\n" for e in entries))
    s = pilot_report.spend(pilot_report.load_runs(tmp_path / "stage1"), cfg)
    assert s["tier_limit_prompt_tokens"] == 100_000
    assert s["calls_over_limit"] == 2 and s["fraction_calls_over_limit"] == 0.5
    assert s["cost_share_over_limit"] == pytest.approx(0.8)
    assert s["cache_write_1h_tokens"] == 0


@needs_env
def test_fake_pipeline_through_all_three_stages(tmp_path, monkeypatch):
    cfg = hconfig.load()
    cfg["schedule"].update(checkpoints=[2, 4], branch_steps=2, repeats=1, extra_arms=[])
    runs_dir, cache = tmp_path / "runs", tmp_path / "cache"
    kw = dict(cfg=cfg, runs_dir=runs_dir, repeats=1, task_ids=["render-template-str"], fake=True,
              commit=False, push=False, cache_root=cache)

    r0 = pilot.run_stage("stage0", variant=None, **kw)
    assert r0["completed_runs"] == ["stage0-render-template-str-smoke1", "stage0-render-template-str-base"]
    smoke = runs_dir / "stage0" / "stage0-render-template-str-smoke1"
    assert json.loads((smoke / "summary.json").read_text())["ledger"]["calls"] == 1
    for f in ["manifest.json", "summary.json", "outcomes.jsonl", "ledger.jsonl", "store.bundle",
              "checkpoints/cp1.json.gz", "trajectories/base.json.gz"]:
        assert (smoke / f).exists(), f
    rep0 = json.loads((runs_dir / "stage0" / "report.json").read_text())
    assert set(rep0["stage0"]["checks"]) >= {"usage_mapping", "cache_reads_from_call_2", "no_1h_cache_writes"}
    assert "Calls with a prompt over 100,000 tokens" in (runs_dir / "stage0" / "REPORT.md").read_text()

    class NoRun:                                                       # resume: completed runs never re-run
        def __init__(self, *a, **k):
            raise AssertionError("a completed run was started again")
    with monkeypatch.context() as m:
        m.setattr(pilot, "TaskRun", NoRun)
        again = pilot.run_stage("stage0", variant=None, **kw)
    assert again["completed_runs"] == r0["completed_runs"]

    pilot.check_gate("stage1", runs_dir, None)
    pilot.run_stage("stage1", variant=None, **kw)
    s1 = json.loads((runs_dir / "stage1" / "report.json").read_text())["stage1"]["by_variant_and_checkpoint"]
    assert {k.split(" | ")[0] for k in s1} == {"base", "lazy_names"}
    assert all(v["n"] >= 1 and v["fail_fixed"] == 1.0 for v in s1.values())   # the script never does the task

    pilot.check_gate("stage2", runs_dir, "base")
    pilot.run_stage("stage2", variant="base", **kw)
    s2 = json.loads((runs_dir / "stage2" / "report.json").read_text())["stage2"]
    assert s2["episodes"] == 1 and s2["natural_unsolved_checkpoints"] == 2
    from policies.baselines import baselines
    assert set(s2["baselines"]) == {p.name for p in baselines()}
    assert "Failed checkpoints to inspect by hand" in (runs_dir / "stage2" / "REPORT.md").read_text()


def test_runs_whose_worst_case_exceeds_the_per_run_cap_are_refused():
    cfg = hconfig.load()
    cfg["schedule"].update(step_cap=30, checkpoints=[10, 20], branch_steps=10, repeats=3, extra_arms=["restart_full"])
    full = dict(run_id="a", base_only=False)
    extra = dict(run_id="b", base_only=False, checkpoints_from=Path("x"))
    cfg["budget"]["max_calls"] = 336
    with pytest.raises(SystemExit, match="a may need 337 calls"):
        pilot.check_run_caps(cfg, [full])
    pilot.check_run_caps(cfg, [extra])                  # restart_full only: at most 117
    cfg["budget"]["max_calls"] = 337
    pilot.check_run_caps(cfg, [full, extra])


def test_heldout_stage_is_the_nine_heldout_tasks_and_needs_the_fixed_policy(monkeypatch, tmp_path):
    jobs = pilot.jobs("heldout-issues", variant=None, repeats=3, task_ids=None)
    assert len(jobs) == 9 and all(j["task"].split == "heldout" and not j["base_only"] for j in jobs)
    monkeypatch.setattr(pilot, "REPO_ROOT", tmp_path)
    with pytest.raises(SystemExit, match="heldout-issues needs results/nov25/REPORT.md"):
        pilot.check_gate("heldout-issues", tmp_path, None)
