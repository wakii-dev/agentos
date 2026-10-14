"""Tests for EU AI Act human oversight controls."""

import pytest

from services.runtime.eu_ai_act.human_oversight import (
    HumanOversightController,
    OversightAction,
    OversightMode,
    oversight_controller,
)


@pytest.fixture
def controller():
    return HumanOversightController()


class TestStopMode:
    """Article 14 — Stop mode."""

    def test_stop_halts_workflow(self, controller):
        action = controller.stop(
            workflow_id="finance.tax_reconciliation.v2",
            run_id="run-001",
            actor="manager@frt.vn",
            reason="Suspected data corruption",
        )
        assert action.mode == OversightMode.STOP
        assert action.outcome == "workflow_halted"
        assert action.workflow_id == "finance.tax_reconciliation.v2"

    def test_stop_records_action(self, controller):
        controller.stop(
            workflow_id="wf1", run_id="r1", actor="user", reason="test"
        )
        actions = controller.get_actions("wf1")
        assert len(actions) == 1


class TestOverrideMode:
    """Article 14 — Override mode."""

    def test_override_replaces_output(self, controller):
        action = controller.override(
            workflow_id="hr.payroll_anomaly.v1",
            run_id="run-002",
            step_id="step-classify",
            actor="hr_lead@frt.vn",
            reason="AI misclassified employee",
            replacement_output={"classification": "normal"},
        )
        assert action.mode == OversightMode.OVERRIDE
        assert action.outcome == "output_replaced"
        assert action.step_id == "step-classify"


class TestInterveneMode:
    """Article 14 — Intervene mode."""

    def test_intervene_modifies_operation(self, controller):
        action = controller.intervene(
            workflow_id="finance.tax_reconciliation.v2",
            run_id="run-003",
            step_id="step-reconcile",
            actor="tax_lead@frt.vn",
            reason="Need to adjust threshold",
            modification="threshold changed from 0.01 to 0.05",
        )
        assert action.mode == OversightMode.INTERVENE
        assert "threshold" in action.outcome


class TestAuditMode:
    """Article 14 — Audit mode."""

    def test_audit_records_findings(self, controller):
        action = controller.audit(
            workflow_id="finance.tax_reconciliation.v2",
            run_id="run-004",
            actor="auditor@frt.vn",
            findings="All decisions within acceptable parameters",
        )
        assert action.mode == OversightMode.AUDIT
        assert "acceptable" in action.outcome


class TestControllerIntegration:
    """Integration tests for oversight controller."""

    def test_get_actions_filtered(self, controller):
        controller.stop(workflow_id="wf1", run_id="r1", actor="u", reason="t")
        controller.audit(workflow_id="wf2", run_id="r2", actor="u")
        assert len(controller.get_actions("wf1")) == 1
        assert len(controller.get_actions("wf2")) == 1
        assert len(controller.get_actions()) == 2

    def test_all_modes_trigger_correct_path(self, controller):
        controller.stop(workflow_id="wf", run_id="r", actor="u", reason="t")
        controller.override(
            workflow_id="wf", run_id="r", step_id="s", actor="u", reason="t"
        )
        controller.intervene(
            workflow_id="wf", run_id="r", step_id="s", actor="u", reason="t"
        )
        controller.audit(workflow_id="wf", run_id="r", actor="u")
        actions = controller.get_actions("wf")
        modes = [a.mode for a in actions]
        assert OversightMode.STOP in modes
        assert OversightMode.OVERRIDE in modes
        assert OversightMode.INTERVENE in modes
        assert OversightMode.AUDIT in modes

    def test_singleton_exists(self):
        assert oversight_controller is not None
