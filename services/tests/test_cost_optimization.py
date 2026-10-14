"""Tests for adaptive model routing — WS 3.5 Deliverable 1."""
from __future__ import annotations

import pytest

from services.runtime.cost_optimization.adaptive_router import (
    AdaptiveRouter,
    LatencyBudget,
    ModelTier,
    RiskLevel,
    TaskComplexity,
)


class TestAdaptiveRouterDecisionMatrix:
    """Test all decision paths in the routing matrix."""

    def setup_method(self):
        self.router = AdaptiveRouter(tenant_id="test-tenant")

    def test_simple_low_risk_routes_cheap(self):
        decision = self.router.route("simple", "low", "normal")
        assert decision.tier == ModelTier.CHEAP
        assert decision.model == "haiku"

    def test_simple_medium_risk_routes_cheap(self):
        decision = self.router.route("simple", "medium", "normal")
        assert decision.tier == ModelTier.CHEAP

    def test_simple_high_risk_routes_balanced(self):
        decision = self.router.route("simple", "high", "normal")
        assert decision.tier == ModelTier.BALANCED

    def test_critical_risk_always_premium(self):
        """Critical risk → premium regardless of complexity/latency."""
        for complexity in TaskComplexity:
            for latency in LatencyBudget:
                decision = self.router.route(complexity, "critical", latency)
                assert decision.tier == ModelTier.PREMIUM, (
                    f"Expected premium for {complexity}/{latency}"
                )

    def test_moderate_low_tight_routes_cheap(self):
        decision = self.router.route("moderate", "low", "tight")
        assert decision.tier == ModelTier.CHEAP

    def test_moderate_medium_routes_balanced(self):
        decision = self.router.route("moderate", "medium", "normal")
        assert decision.tier == ModelTier.BALANCED

    def test_complex_low_routes_balanced(self):
        decision = self.router.route("complex", "low", "normal")
        assert decision.tier == ModelTier.BALANCED

    def test_complex_high_tight_routes_premium(self):
        decision = self.router.route("complex", "high", "tight")
        assert decision.tier == ModelTier.PREMIUM

    def test_complex_high_relaxed_routes_balanced(self):
        decision = self.router.route("complex", "high", "relaxed")
        assert decision.tier == ModelTier.BALANCED


class TestAdaptiveRouterCostTracking:
    """Test cost recording and statistics."""

    def setup_method(self):
        self.router = AdaptiveRouter(tenant_id="cost-test")

    def test_record_cost_haiku(self):
        decision = self.router.route("simple", "low")
        cost = self.router.record_cost(decision, input_tokens=1000, output_tokens=500)
        # haiku: 1K * 0.00025 + 0.5K * 0.00125 = 0.000875
        assert abs(cost - 0.000875) < 1e-6

    def test_record_cost_opus(self):
        decision = self.router.route("complex", "critical")
        cost = self.router.record_cost(decision, input_tokens=1000, output_tokens=1000)
        # opus: 1K * 0.015 + 1K * 0.075 = 0.09
        assert abs(cost - 0.09) < 1e-6

    def test_stats_aggregation(self):
        d1 = self.router.route("simple", "low")
        self.router.record_cost(d1, 100, 50)
        d2 = self.router.route("complex", "critical")
        self.router.record_cost(d2, 200, 100)

        stats = self.router.get_stats()
        assert stats["total_decisions"] == 2
        assert stats["total_cost_usd"] > 0
        assert "cheap" in stats["by_tier"]
        assert "premium" in stats["by_tier"]

    def test_enum_string_input(self):
        """Verify string inputs are accepted and converted."""
        decision = self.router.route("simple", "low", "tight")
        assert decision.complexity == TaskComplexity.SIMPLE
        assert decision.risk == RiskLevel.LOW
        assert decision.latency_budget == LatencyBudget.TIGHT


class TestAdaptiveRouterIntegration:
    """Integration with Phase 2 model router concepts."""

    def test_tier_models_mapping(self):
        from services.runtime.cost_optimization.adaptive_router import TIER_MODELS
        assert "haiku" in TIER_MODELS[ModelTier.CHEAP]
        assert "sonnet" in TIER_MODELS[ModelTier.BALANCED]
        assert "opus" in TIER_MODELS[ModelTier.PREMIUM]

    def test_model_costs_complete(self):
        from services.runtime.cost_optimization.adaptive_router import MODEL_COSTS
        for model in ["haiku", "sonnet", "opus", "llama-3.1-8b-ft", "llama-3.1-70b-ft"]:
            assert model in MODEL_COSTS
            assert "input" in MODEL_COSTS[model]
            assert "output" in MODEL_COSTS[model]
