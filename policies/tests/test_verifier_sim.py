"""Tests for policies/verifier_sim.py on hand-made STOPGRID tasks."""
import pytest

from policies import stopgrid as sg
from policies import verifier_sim as vs


def task(name, solved, cost=0.001):
    steps = tuple(sg.Step(step=i + 1, solved=y, submitted=i == len(solved) - 1, visible="fail", check="none",
                          cost=cost * (i + 1)) for i, y in enumerate(solved))
    return sg.Task(name, steps)


TASKS = [task("a", [0, 0, 1, 1, 1, 1]), task("b", [0, 0, 0, 0]), task("c", [1, 1, 1]), task("d", [0, 1, 0, 1, 1])]


def test_perfect_free_verifier_is_the_oracle_stop():
    for t in TASKS:
        r = vs.expect(t, 1.0, 0.0, 1, 0.0)
        i = sg.oracle_solved(t)
        assert r["success"] == pytest.approx(t.steps[i].solved) and r["cost_usd"] == pytest.approx(t.steps[i].cost)


def test_silent_verifier_is_the_plain_agent_plus_its_calls():
    for t in TASKS:
        r = vs.expect(t, 0.0, 0.0, 1, 0.01)
        n = len(vs.schedule(t, 1))
        assert r["success"] == t.steps[-1].solved
        assert r["cost_usd"] == pytest.approx(t.steps[-1].cost + 0.01 * n) and r["calls"] == n


def test_never_verifies_at_the_last_step_and_respects_k():
    t = TASKS[0]
    assert vs.schedule(t, 1) == [0, 1, 2, 3, 4]
    assert vs.schedule(t, 5) == [4]


def test_expectation_matches_hand_computation():
    t = task("x", [0, 1, 1])      # verify after steps 1 and 2
    r = vs.expect(t, 0.5, 0.2, 1, 0.0)
    # stop at 1 w.p. 0.2 (unsolved); at 2 w.p. 0.8*0.5 (solved); else end (solved) w.p. 0.4
    assert r["success"] == pytest.approx(0.4 + 0.4)
    assert r["cost_usd"] == pytest.approx(0.2 * 0.001 + 0.4 * 0.002 + 0.4 * 0.003)


def test_false_positives_hurt_and_break_even_is_zero_gain():
    lo, hi = (vs.evaluate(TASKS, 1.0, f, 1, 0.0)["reward_diff"][0] for f in (0.0, 0.3))
    assert hi < lo
    be = vs.break_even(TASKS, 1.0, 0.0, 1)
    assert be is not None and vs.evaluate(TASKS, 1.0, 0.0, 1, be)["reward_diff"][0] == pytest.approx(0.0, abs=1e-9)
    f = vs.max_fpr(TASKS, 1.0, 1)
    assert vs.evaluate(TASKS, 1.0, f, 1, 0.0)["reward_diff"][0] >= -1e-9
