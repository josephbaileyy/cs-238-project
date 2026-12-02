"""DeepSWE support (Dec 1): branch length from the run's schedule, and the policies.deepswe analysis."""
from pathlib import Path

import pytest

from policies import pomdp
from policies.baselines import Observation

REPO = Path(__file__).resolve().parents[2]
DEEP = REPO / "runs" / "deepswe-full"


def obs(step, cap, branch):
    return Observation(label=f"cp{step}", kind="fixed", step=step, steps_left=cap - step, is_last=False,
                       submitted=False, visible_pass=False, visible_failed=0, tokens_so_far=0, branch_steps=branch)


def test_is_last_uses_the_runs_branch_length():
    assert pomdp.is_last(obs(20, 30, 10))            # 30/10 schedule: cp20 is the last decision point
    assert not pomdp.is_last(obs(10, 30, 10))
    assert pomdp.is_last(obs(40, 60, 20))            # DeepSWE 60/20: cp40 is last
    assert not pomdp.is_last(obs(20, 60, 20))
    assert Observation(label="x", kind="fixed", step=1, steps_left=1, is_last=False, submitted=False,
                       visible_pass=False, visible_failed=0, tokens_so_far=0).branch_steps == 10


@pytest.mark.skipif(not DEEP.is_dir(), reason="DeepSWE run data not checked out")
def test_deepswe_analysis_reproduces_the_reports():
    from policies import deepswe
    res = deepswe.run()                               # raises if voi and the progress report disagree
    assert res["tasks"] == 20 and res["reproduction_checks"] > 0
    m = res["headroom"]
    assert m["oracle_cross_fit"] <= m["oracle_in_sample"]
    eb = res["equal_budget"]
    assert eb["equal"]["points"] + eb["restart_full_longer"]["points"] == res["decision_points"]
