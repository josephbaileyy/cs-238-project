"""SharedSpendLog: concurrent task threads can't overshoot the cumulative caps. No Docker, no API."""

from __future__ import annotations

import threading
import time

import pytest

from harness.ledger import BudgetExceeded, SharedSpendLog


def test_reservations_hold_the_cap_across_threads(tmp_path):
    spend = SharedSpendLog(tmp_path / "ledger.jsonl", max_total_calls=1000, max_total_cost_usd=1.0)
    passed, refused = [], []
    barrier = threading.Barrier(8)

    def worker():
        barrier.wait()
        for _ in range(10):
            try:
                spend.check(0.05)            # worst case 5 cents per call
            except BudgetExceeded:
                refused.append(1)
                return
            time.sleep(0.01)                 # the "model call", while others check
            spend.append({"cost_usd": 0.05})
            passed.append(1)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(passed) == 20 and spend.cost == pytest.approx(1.0)   # exactly the cap, never over
    assert len(refused) == 8
    spend.release()


def test_unrecorded_call_releases_its_reservation_on_the_next_check(tmp_path):
    spend = SharedSpendLog(tmp_path / "ledger.jsonl", max_total_calls=2, max_total_cost_usd=10.0)
    spend.check(0.1)          # call fails before it is recorded
    spend.check(0.1)          # same thread: the stale reservation is dropped, not doubled
    spend.append({"cost_usd": 0.1})
    spend.check(0.1)
    spend.append({"cost_usd": 0.1})
    with pytest.raises(BudgetExceeded):
        spend.check(0.1)
    spend.close()             # a task finishing doesn't drop the batch's lock
    with pytest.raises(RuntimeError):
        SharedSpendLog(tmp_path / "ledger.jsonl", max_total_calls=2, max_total_cost_usd=10.0)
    spend.release()
