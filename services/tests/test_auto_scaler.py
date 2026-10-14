"""Tests for self-healing auto scaler."""
import pytest
from services.runtime.self_healing.auto_scaler import AutoScaler, ScaleDirection


class TestAutoScaler:
    def test_scale_up_on_high_queue(self):
        scaler = AutoScaler(min_workers=1, max_workers=10, queue_depth_per_worker=5)
        decision = scaler.evaluate(queue_depth=25, cost_budget_remaining_pct=80.0)
        assert decision.direction == ScaleDirection.UP
        assert decision.desired_workers == 5

    def test_scale_down_on_low_queue(self):
        scaler = AutoScaler(min_workers=1, max_workers=10, queue_depth_per_worker=5)
        scaler.evaluate(queue_depth=25, cost_budget_remaining_pct=80.0)
        decision = scaler.evaluate(queue_depth=3, cost_budget_remaining_pct=80.0)
        assert decision.direction == ScaleDirection.DOWN
        assert decision.desired_workers == 1

    def test_cost_cap_prevents_scale_up(self):
        scaler = AutoScaler(min_workers=1, max_workers=10, cost_cap_pct=80.0)
        decision = scaler.evaluate(queue_depth=50, cost_budget_remaining_pct=10.0)
        assert decision.desired_workers == 1
        assert decision.reason == "cost_cap_reached"

    def test_respects_max_workers(self):
        scaler = AutoScaler(min_workers=1, max_workers=3, queue_depth_per_worker=5)
        decision = scaler.evaluate(queue_depth=100, cost_budget_remaining_pct=90.0)
        assert decision.desired_workers == 3

    def test_respects_min_workers(self):
        scaler = AutoScaler(min_workers=2, max_workers=10, queue_depth_per_worker=5)
        decision = scaler.evaluate(queue_depth=0, cost_budget_remaining_pct=90.0)
        assert decision.desired_workers == 2

    def test_hold_when_stable(self):
        scaler = AutoScaler(min_workers=1, max_workers=10, queue_depth_per_worker=5)
        scaler.evaluate(queue_depth=5, cost_budget_remaining_pct=80.0)
        decision = scaler.evaluate(queue_depth=5, cost_budget_remaining_pct=80.0)
        assert decision.direction == ScaleDirection.HOLD

    def test_decisions_tracked(self):
        scaler = AutoScaler()
        scaler.evaluate(queue_depth=10, cost_budget_remaining_pct=80.0)
        scaler.evaluate(queue_depth=20, cost_budget_remaining_pct=80.0)
        assert len(scaler.decisions) == 2
