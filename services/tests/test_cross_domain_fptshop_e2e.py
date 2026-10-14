"""End-to-end test for cross-domain FPTShop overview demo workflow.

Uses mock data only — runs the full orchestration pipeline with fixture data.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from services.runtime.cross_domain.contracts import (
    BankTransaction,
    EntityRef,
    RevenueLine,
    TaxRecord,
)
from services.runtime.cross_domain.entity_resolver import EntityResolver
from services.runtime.cross_domain.orchestrator import CrossDomainOrchestrator
from services.runtime.domain_registry import registry

TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"


@pytest.fixture(autouse=True)
def _register_domains() -> None:
    registry.register("tax_reconciliation", name="Tax", owner_role="finance.tax_lead", default_approver_role="finance.director", template_ids=[])
    registry.register("bank_reconciliation", name="Bank", owner_role="finance.bank_ops", default_approver_role="finance.director", template_ids=[])
    registry.register("revenue_aggregation", name="Revenue", owner_role="finance.controller", default_approver_role="finance.director", template_ids=[])


@pytest.fixture(autouse=True)
def _provision_tenant_domains(monkeypatch) -> None:
    """D3 reads the tenant_domains SoT for tenant scope; provision all domains for this
    E2E (D3's tenant gating is covered in test_cross_domain_rbac)."""
    from services.runtime.cross_domain import rbac as _rbac

    class _AllDomains:
        def __contains__(self, _x: object) -> bool:
            return True

    monkeypatch.setattr(_rbac, "_tenant_enabled_domains", lambda _tid: _AllDomains())


@pytest.fixture
def mock_data() -> dict[str, Any]:
    """Fixture data simulating domain outputs."""
    entity = EntityRef(entity_type="merchant", entity_id="fptshop_hq", source_domain="cross_domain", tenant_id="frt")
    return {
        "tax": TaxRecord(
            entity_ref=entity,
            tax_period="2024-Q1",
            tax_type="VAT",
            declared_amount=Decimal("5000000000"),
            actual_amount=Decimal("4850000000"),
            discrepancy=Decimal("150000000"),
            status="discrepancy",
        ),
        "bank": BankTransaction(
            entity_ref=entity,
            transaction_id="TXN-2024-001",
            transaction_date=__import__("datetime").date(2024, 3, 31),
            amount=Decimal("4850000000"),
            matched=True,
            match_confidence=0.95,
            bank_code="VCB",
        ),
        "revenue": RevenueLine(
            entity_ref=entity,
            period="2024-Q1",
            channel="retail",
            gross_revenue=Decimal("12000000000"),
            net_revenue=Decimal("10200000000"),
            cogs=Decimal("7800000000"),
            margin=Decimal("2400000000"),
            line_items=45000,
        ),
    }


class TestFPTShopE2E:
    def test_demo_workflow_loads(self) -> None:
        path = TEMPLATES_DIR / "cross_domain.fptshop_overview.v1.json"
        workflow = json.loads(path.read_text())
        assert workflow["version"] == 2
        assert len(workflow["domains"]) == 3
        assert len(workflow["nodes"]) == 5

    def test_e2e_with_mock_executor(self, mock_data: dict[str, Any]) -> None:
        """Full E2E: load workflow, execute with mock domain outputs."""
        workflow = json.loads((TEMPLATES_DIR / "cross_domain.fptshop_overview.v1.json").read_text())

        def mock_executor(step: dict[str, Any], step_input: dict[str, Any]) -> dict[str, Any]:
            domain = step.get("domain", "")
            if domain == "tax_reconciliation":
                return {"domain": domain, **mock_data["tax"].model_dump(mode="json")}
            elif domain == "bank_reconciliation":
                return {"domain": domain, **mock_data["bank"].model_dump(mode="json")}
            elif domain == "revenue_aggregation":
                return {"domain": domain, **mock_data["revenue"].model_dump(mode="json")}
            return {"domain": domain, "step_id": step["id"], "status": "completed"}

        orch = CrossDomainOrchestrator(step_executor=mock_executor)
        user_roles = {"finance.tax_lead", "finance.bank_ops", "finance.controller", "finance.director"}
        result = orch.execute(workflow, user_roles=user_roles, tenant_id="frt")

        assert result["status"] == "completed"
        assert len(result["domains_executed"]) == 3

        # Verify aggregate step collected all domain outputs
        agg = result["outputs"]["aggregate_step"]
        assert agg["total_records"] == 3

        # Verify audit trail
        trail = result["audit_trail"]
        assert trail["tenant_id"] == "frt"
        assert len(trail["entries"]) == 5
        assert trail["status"] == "completed"

    def test_e2e_entity_resolution(self, mock_data: dict[str, Any]) -> None:
        """Verify entity resolution works across domains."""
        resolver = EntityResolver()
        # Register entities from different domains
        for domain in ["tax_reconciliation", "bank_reconciliation", "revenue_aggregation"]:
            ref = EntityRef(
                entity_type="merchant",
                entity_id="fptshop_hq",
                source_domain=domain,
                tenant_id="frt",
            )
            resolver.register(ref)

        # Resolve across domains
        results = resolver.resolve("fptshop_hq", "merchant", tenant_id="frt")
        assert len(results) == 3  # Found in all 3 domains

        # Link entities
        groups = resolver.link_entities(results)
        assert "fptshop_hq" in groups
        assert len(groups["fptshop_hq"]) == 3

    def test_e2e_parallel_execution(self) -> None:
        """Verify tax/bank/revenue steps execute before ai_summary (dependency order)."""
        workflow = json.loads((TEMPLATES_DIR / "cross_domain.fptshop_overview.v1.json").read_text())
        execution_order: list[str] = []

        def tracking_executor(step: dict[str, Any], step_input: dict[str, Any]) -> dict[str, Any]:
            execution_order.append(step["id"])
            return {"step_id": step["id"], "domain": step.get("domain", ""), "status": "completed"}

        orch = CrossDomainOrchestrator(step_executor=tracking_executor)
        orch.execute(workflow, tenant_id="frt")

        # tax, bank, revenue should all execute before ai_summary
        # (aggregate_step uses internal _aggregate, not custom executor)
        assert "tax_step" in execution_order
        assert "bank_step" in execution_order
        assert "revenue_step" in execution_order
        assert "ai_summary_step" in execution_order
        summary_idx = execution_order.index("ai_summary_step")
        assert execution_order.index("tax_step") < summary_idx
        assert execution_order.index("bank_step") < summary_idx
        assert execution_order.index("revenue_step") < summary_idx

    def test_e2e_rbac_blocks_unauthorized(self) -> None:
        """Verify RBAC blocks users without required roles."""
        from services.runtime.cross_domain.rbac import InsufficientRolesError

        workflow = json.loads((TEMPLATES_DIR / "cross_domain.fptshop_overview.v1.json").read_text())
        orch = CrossDomainOrchestrator()
        with pytest.raises(InsufficientRolesError):
            orch.execute(workflow, user_roles={"viewer"}, tenant_id="frt")
