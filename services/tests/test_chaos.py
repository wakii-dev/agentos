"""Tests for self-healing chaos engineering."""
import pytest
from services.runtime.self_healing.chaos import ChaosRunner, FaultType, DEFAULT_SCENARIOS


class TestChaos:
    def test_dry_run_no_injection(self):
        runner = ChaosRunner()
        results = runner.run(dry_run=True)
        assert all(r.dry_run for r in results)
        assert all(not r.injected for r in results)

    def test_all_scenarios_covered(self):
        runner = ChaosRunner()
        results = runner.run(dry_run=True)
        types = {r.scenario.fault_type for r in results}
        assert FaultType.MODEL_API_TIMEOUT in types
        assert FaultType.KB_DOWN in types
        assert FaultType.STORE_DOWN in types
        assert FaultType.REDACTOR_FAIL in types
        assert FaultType.MULTI_TENANT_CONTEXT_LOSS in types

    def test_default_scenarios_count(self):
        assert len(DEFAULT_SCENARIOS) == 5

    def test_summary_output(self):
        runner = ChaosRunner()
        runner.run(dry_run=True)
        summary = runner.summary()
        assert summary["total_scenarios"] == 5
        assert summary["dry_run"] == 5
        assert summary["injected"] == 0

    def test_blast_radius_single_tenant(self):
        runner = ChaosRunner()
        for scenario in runner.scenarios:
            assert scenario.blast_radius == "single_tenant"

    def test_custom_scenarios(self):
        from services.runtime.self_healing.chaos import FaultScenario
        custom = [FaultScenario(FaultType.KB_DOWN, 0.5, 10)]
        runner = ChaosRunner(scenarios=custom)
        results = runner.run(dry_run=True)
        assert len(results) == 1
