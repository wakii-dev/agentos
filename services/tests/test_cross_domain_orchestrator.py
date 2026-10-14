"""Tests for cross-domain orchestrator engine."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from services.runtime.cross_domain.orchestrator import CrossDomainOrchestrator
from services.runtime.cross_domain.rbac import InsufficientRolesError
from services.runtime.domain_registry import registry

TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"


@pytest.fixture(autouse=True)
def _register_domains() -> None:
    registry.register("tax_reconciliation", name="Tax", owner_role="finance.tax_lead", default_approver_role="finance.director", template_ids=[])
    registry.register("bank_reconciliation", name="Bank", owner_role="finance.bank_ops", default_approver_role="finance.director", template_ids=[])
    registry.register("revenue_aggregation", name="Revenue", owner_role="finance.controller", default_approver_role="finance.director", template_ids=[])


@pytest.fixture(autouse=True)
def _provision_tenant_domains(monkeypatch) -> None:
    """D3 reads the tenant_domains SoT (not the domain_registry) for tenant scope.
    These tests exercise orchestrator LOGIC + ROLE-RBAC, so provision all domains for
    every tenant (D3's tenant gating itself is covered in test_cross_domain_rbac)."""
    from services.runtime.cross_domain import rbac as _rbac

    class _AllDomains:
        def __contains__(self, _x: object) -> bool:
            return True

    monkeypatch.setattr(_rbac, "_tenant_enabled_domains", lambda _tid: _AllDomains())


@pytest.fixture
def demo_workflow() -> dict:
    return json.loads((TEMPLATES_DIR / "cross_domain.fptshop_overview.v1.json").read_text())


@pytest.fixture
def all_roles() -> set[str]:
    return {"finance.tax_lead", "finance.bank_ops", "finance.controller", "finance.director"}


class TestCrossDomainOrchestrator:
    def test_execute_demo_workflow(self, demo_workflow: dict, all_roles: set[str]) -> None:
        orch = CrossDomainOrchestrator()
        result = orch.execute(demo_workflow, user_roles=all_roles, tenant_id="t1")
        assert result["status"] == "completed"
        assert result["run_id"]
        assert "tax_reconciliation" in result["domains_executed"]
        assert "bank_reconciliation" in result["domains_executed"]
        assert "revenue_aggregation" in result["domains_executed"]

    def test_audit_trail_generated(self, demo_workflow: dict, all_roles: set[str]) -> None:
        orch = CrossDomainOrchestrator()
        result = orch.execute(demo_workflow, user_roles=all_roles, tenant_id="t1")
        trail = result["audit_trail"]
        assert trail["status"] == "completed"
        assert trail["tenant_id"] == "t1"
        assert len(trail["entries"]) == 5  # 5 nodes

    def test_rbac_enforcement(self, demo_workflow: dict) -> None:
        orch = CrossDomainOrchestrator()
        with pytest.raises(InsufficientRolesError):
            orch.execute(demo_workflow, user_roles={"viewer"}, tenant_id="t1")

    def test_rbac_skipped_when_no_roles_provided(self, demo_workflow: dict) -> None:
        orch = CrossDomainOrchestrator()
        result = orch.execute(demo_workflow, tenant_id="t1")
        assert result["status"] == "completed"

    def test_custom_step_executor(self, demo_workflow: dict, all_roles: set[str]) -> None:
        executed: list[str] = []

        def custom_exec(step: dict[str, Any], step_input: dict[str, Any]) -> dict[str, Any]:
            executed.append(step["id"])
            return {"step_id": step["id"], "custom": True}

        orch = CrossDomainOrchestrator(step_executor=custom_exec)
        result = orch.execute(demo_workflow, user_roles=all_roles)
        # aggregate step uses internal _aggregate, not custom executor
        assert "tax_step" in executed
        assert "bank_step" in executed
        assert "revenue_step" in executed
        assert "ai_summary_step" in executed

    def test_aggregate_step_merges_outputs(self, demo_workflow: dict, all_roles: set[str]) -> None:
        orch = CrossDomainOrchestrator()
        result = orch.execute(demo_workflow, user_roles=all_roles)
        agg_output = result["outputs"]["aggregate_step"]
        assert agg_output["total_records"] == 3  # 3 source steps
        assert len(agg_output["records"]) == 3

    def test_entity_stats_populated(self, demo_workflow: dict, all_roles: set[str]) -> None:
        orch = CrossDomainOrchestrator()
        result = orch.execute(demo_workflow, user_roles=all_roles)
        stats = result["entity_stats"]
        assert stats["total_entities"] >= 1  # entity hints registered

    def test_minimal_workflow(self, all_roles: set[str]) -> None:
        """Minimal v2 workflow with single domain."""
        workflow = {
            "version": 2,
            "metadata": {"name": "minimal"},
            "domains": [{"id": "tax_reconciliation", "version": "1.0.0"}],
            "nodes": [{"id": "s1", "data": {"stepType": "reconcile", "domain": "tax_reconciliation"}}],
            "edges": [],
        }
        orch = CrossDomainOrchestrator()
        result = orch.execute(workflow, user_roles=all_roles)
        assert result["status"] == "completed"
        assert len(result["outputs"]) == 1
