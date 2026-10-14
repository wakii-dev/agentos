"""Scaffold tests for Sprint 11 multi-domain orchestrator modules."""
from __future__ import annotations

import pytest

from services.runtime.events import RunStarted, StepCompleted, ApprovalRequested, ApprovalDecided, RunFinished, ArtifactReady
from services.runtime.domain_registry import DomainRegistry, DomainSpec, registry
from services.runtime.event_bus import InProcessEventBus, bus_v2


def test_registry_register_and_lookup():
    """Registry register/lookup round-trip."""
    reg = DomainRegistry()
    reg.register(
        "finance",
        name="Finance",
        owner_role="finance_admin",
        default_approver_role="finance_manager",
        template_ids=["finance.tax_reconciliation.v1"],
    )
    spec = reg.lookup("finance")
    assert spec is not None
    assert spec.domain_id == "finance"
    assert spec.name == "Finance"
    assert spec.owner_role == "finance_admin"
    assert reg.lookup("nonexistent") is None
    assert len(reg.list_domains()) == 1


@pytest.mark.anyio
async def test_event_bus_publish_subscribe_roundtrip():
    """InProcessEventBus publish/subscribe delivers events to handlers."""
    bus = InProcessEventBus()
    received = []

    async def handler(event):
        received.append(event)

    bus.subscribe("RunStarted", handler)

    event = RunStarted(
        run_id="r1",
        workflow_id="w1",
        domain="finance",
        initiator="user",
        started_at="2026-05-17T22:00:00Z",
        inputs_summary={},
    )
    await bus.publish(event)

    assert len(received) == 1
    assert received[0].run_id == "r1"
    assert received[0].event_type == "RunStarted"
