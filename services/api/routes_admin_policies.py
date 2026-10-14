"""Approval-governance policy API (admin).

Closes a FE→missing-backend dead wiring: the admin "Approval governance" page
already calls ``GET /admin/policies`` and ``POST /admin/policies`` to read/edit
three numeric approval thresholds, but no handler existed.

  - ``GET  /admin/policies`` → effective thresholds (stored value or fail-safe
    default).
  - ``POST /admin/policies`` → upsert the thresholds.

Both gate the ``rbac.admin`` permission (admin-only, DB-overridable RBAC matrix
with a platform.admin floor). The thresholds are PLATFORM-LEVEL (the FE sends no
tenant) and persisted in the shared ``tenant_config`` key-value SoT via
``governance_policy_store`` — see that module for the source-of-truth rationale
and the per-tenant future-extension note.

NOT-YET-ENFORCED (honest scope): persisting these thresholds makes them durable
and admin-editable, but the runtime executor (``executor_governance.py``) does
NOT consume them today — it gates approvals on ``step.guard`` / ``approver_role``.
Wiring the executor to honour these numbers is a deliberate follow-up; this
endpoint is honest config, not a live policy switch. See ``governance_policy_store``.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem
from ..runtime import governance_policy_store as policy_store

router = APIRouter(tags=["admin-policies"])


def _get_store():
    from .app import get_store
    return get_store()


class PolicyBody(BaseModel):
    auto_approve_below: float
    escalation_threshold: float
    max_approvers: int


def _validate(body: PolicyBody) -> None:
    """422 unless all three values are non-negative and max_approvers is positive."""
    errors: list[str] = []
    if body.auto_approve_below < 0:
        errors.append("auto_approve_below must be >= 0")
    if body.escalation_threshold < 0:
        errors.append("escalation_threshold must be >= 0")
    if body.max_approvers < 1:
        errors.append("max_approvers must be a positive integer (>= 1)")
    if errors:
        from .error_models import ValidationIssue
        issues = [
            ValidationIssue(
                code="POLICY_INVALID", detail=msg,
                location={"scope": "admin_policies", "phase": "admin"},
            )
            for msg in errors
        ]
        raise workflow_problem(
            "POLICY_INVALID",
            detail="Giá trị policy không hợp lệ: " + "; ".join(errors),
            detail_en="Policy values are invalid: " + "; ".join(errors),
            resolution="Kiểm tra: auto_approve_below và escalation_threshold >= 0; max_approvers >= 1.",
            resolution_en="Check: auto_approve_below and escalation_threshold >= 0; max_approvers >= 1.",
            scope="admin_policies", phase="admin",
            phase_label="Quản lý policy", phase_label_en="Policy management",
            step_name="Cập nhật policy", step_name_en="Update policy",
            step_task="Nhập giá trị ngưỡng hợp lệ.",
            step_task_en="Enter valid threshold values.",
            errors=issues,
        )


@router.get("/admin/policies")
def get_policies(_p: Principal = Depends(require_permission("rbac.admin"))) -> dict:
    """Return the effective platform approval-governance thresholds."""
    return policy_store.get_policy(_get_store())


@router.post("/admin/policies")
@canonical_errors("POLICY_INVALID")
def set_policies(
    body: PolicyBody,
    _p: Principal = Depends(require_permission("rbac.admin")),
) -> dict:
    """Validate + upsert the platform approval-governance thresholds."""
    _validate(body)
    policy_store.set_policy(
        _get_store(),
        auto_approve_below=body.auto_approve_below,
        escalation_threshold=body.escalation_threshold,
        max_approvers=body.max_approvers,
    )
    return {"ok": True}
