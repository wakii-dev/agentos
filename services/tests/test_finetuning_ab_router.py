"""Tests for fine-tuning A/B router."""
from __future__ import annotations

import pytest

from services.runtime.finetuning.ab_router import ABConfig, ABResult, ABRouter


class TestABRouterSelection:
    def test_default_mostly_baseline(self):
        config = ABConfig(use_case="uc1_tax_invoice")
        router = ABRouter(config, seed=42)
        arms = [router.select_arm() for _ in range(1000)]
        ft_pct = arms.count("finetuned") / len(arms)
        # Should be ~10% finetuned
        assert 0.05 < ft_pct < 0.15

    def test_kill_switch_forces_baseline(self):
        config = ABConfig(use_case="uc1_tax_invoice", kill_switch=True)
        router = ABRouter(config, seed=42)
        arms = [router.select_arm() for _ in range(100)]
        assert all(a == "baseline" for a in arms)

    def test_tenant_override(self):
        config = ABConfig(
            use_case="uc1_tax_invoice",
            tenant_overrides={"longchau": 0.5},
        )
        router = ABRouter(config, seed=42)
        arms = [router.select_arm("longchau") for _ in range(1000)]
        ft_pct = arms.count("finetuned") / len(arms)
        # Should be ~50% for longchau
        assert 0.4 < ft_pct < 0.6

    def test_default_tenant_uses_global_weight(self):
        config = ABConfig(
            use_case="uc1_tax_invoice",
            finetuned_weight=0.3,
            tenant_overrides={"longchau": 0.8},
        )
        router = ABRouter(config, seed=42)
        arms = [router.select_arm("fptshop") for _ in range(1000)]
        ft_pct = arms.count("finetuned") / len(arms)
        # fptshop should use global 30%
        assert 0.2 < ft_pct < 0.4


class TestABRouterModel:
    def test_baseline_model(self):
        config = ABConfig(use_case="uc1", baseline_model="sonnet", finetuned_model="llama-ft")
        router = ABRouter(config)
        assert router.get_model("baseline") == "sonnet"
        assert router.get_model("finetuned") == "llama-ft"


class TestABRouterCostTracking:
    def test_records_cost(self):
        config = ABConfig(use_case="uc1_tax_invoice")
        router = ABRouter(config, seed=42)
        result = router.record_result(
            arm="baseline", tenant_id="default",
            latency_ms=150.0, input_tokens=500, output_tokens=200,
        )
        assert isinstance(result, ABResult)
        assert result.arm == "baseline"
        assert result.cost_usd > 0
        assert result.latency_ms == 150.0

    def test_finetuned_cheaper_than_baseline(self):
        config = ABConfig(use_case="uc1_tax_invoice")
        router = ABRouter(config, seed=42)
        baseline = router.record_result("baseline", input_tokens=1000, output_tokens=500)
        finetuned = router.record_result("finetuned", input_tokens=1000, output_tokens=500)
        assert finetuned.cost_usd < baseline.cost_usd

    def test_stats_aggregation(self):
        config = ABConfig(use_case="uc1_tax_invoice")
        router = ABRouter(config, seed=42)
        for _ in range(5):
            router.record_result("baseline", latency_ms=100.0, input_tokens=100, output_tokens=50)
        for _ in range(3):
            router.record_result("finetuned", latency_ms=50.0, input_tokens=100, output_tokens=50)

        stats = router.get_stats()
        assert stats["use_case"] == "uc1_tax_invoice"
        assert stats["arms"]["baseline"]["count"] == 5
        assert stats["arms"]["finetuned"]["count"] == 3
        assert stats["arms"]["baseline"]["avg_latency_ms"] == 100.0
        assert stats["arms"]["finetuned"]["avg_latency_ms"] == 50.0

    def test_empty_stats(self):
        config = ABConfig(use_case="uc1_tax_invoice")
        router = ABRouter(config)
        stats = router.get_stats()
        assert stats["arms"]["baseline"]["count"] == 0
        assert stats["arms"]["finetuned"]["count"] == 0
