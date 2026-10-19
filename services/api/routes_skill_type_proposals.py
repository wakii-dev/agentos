"""Worker-type proposal queue API (authoring-loop Gap B).

The proposal store (services/runtime/skill_types/proposals.py) already has
list/approve/reject/propose logic but no HTTP surface — this router exposes it:

  - ``GET  /skill-type-proposals``            — list (tenant-scoped)               [R-B1]
  - ``POST /skill-type-proposals``            — propose a new type                 [R-B1]
  - ``POST /skill-type-proposals/{id}/approve`` — approve + register the type      [R-B2]
  - ``POST /skill-type-proposals/{id}/reject``  — reject with reason               [R-B2]

Tenant isolation: a non-admin sees and acts only on proposals in their own
chain (plus legacy un-stamped ``""`` proposals); a platform admin sees all.
Approve/reject is gated to finance.approver / platform.admin (mirrors
``/approvals/{id}/decide``); proposing is open to the authoring roles.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .auth import Principal, require_permission, tenant_of
from .errors import canonical_errors, workflow_problem
from ..runtime.skill_types import proposals as proposals_store
from ..runtime.skill_types import get_skill_type

logger = logging.getLogger("agentos.api.skill_type_proposals")

router = APIRouter(prefix="/skill-type-proposals", tags=["worker-type-proposals"])

# config-sot P4 (§3D): the propose / review / list role tuples moved into the
# DB-overridable RBAC matrix. ``skill_type.propose`` = authoring group;
# ``skill_type.review`` = approver + admin; ``skill_type.list`` = dedup(propose ∪
# review). Code defaults (= the old tuples) live in ``permissions.PERMISSIONS``.
# Tenant scoping (``_visible_to``) is still applied on top of the role gate.


def _visible_to(p: Principal, proposal: dict) -> bool:
    """A proposal is visible to a non-admin only within their OWN tenant. Admins
    see everything. Legacy un-stamped (``tenant_id == ""``) proposals are visible
    to admins ONLY — a non-admin must never list or act on a proposal that belongs
    to no tenant (hard tenant-isolation boundary, fail-closed)."""
    if p.is_admin:
        return True
    tid = proposal.get("tenant_id") or ""
    return tid != "" and tid == tenant_of(p)


class ProposeBody(BaseModel):
    proposed_id: str
    reason: str
    suggested_config_schema: dict


class RejectBody(BaseModel):
    reason: str


class EditBody(BaseModel):
    # proposed_id is immutable — only the reason + schema may be edited.
    reason: str | None = None
    suggested_config_schema: dict | None = None


def _require_owner(p: Principal, proposal: dict) -> None:
    """Owner authz dimension layered ON TOP of the role gate."""
    if p.is_admin:
        return
    if proposal.get("proposed_by") != p.username:
        raise workflow_problem(
            "PROPOSAL_NOT_OWNER",
            detail="Chỉ chủ sở hữu đề xuất mới có thể thực hiện thao tác này.",
            detail_en="Only the proposal owner can perform this action.",
            resolution="Liên hệ người đề xuất hoặc quản trị viên.",
            resolution_en="Contact the proposer or an administrator.",
            scope="worker_proposal", phase="proposal",
            phase_label="Quản lý đề xuất", phase_label_en="Proposal management",
            step_name="Kiểm tra quyền sở hữu", step_name_en="Owner check",
            step_task="Xác minh quyền sở hữu đề xuất.",
            step_task_en="Verify ownership of the proposal.",
        )


def _audit(proposal_id: str, tenant_id: str, actor: str, action: str,
           before_state: dict | None, after_state: dict | None) -> None:
    """Best-effort mirror of a lifecycle event to the central audit log for the
    cross-platform /audit page. Never raises — a failed audit must not fail the
    decision (defence in depth on top of record_audit_event's own swallow)."""
    try:
        from ..runtime.ai.ai_team_audit import record_audit_event
        record_audit_event(
            tenant_id=tenant_id or "",
            session_id=proposal_id,
            user_id=actor,
            action=action,
            before_state=before_state,
            after_state=after_state,
        )
    except Exception as exc:  # pragma: no cover - defensive, audit is best-effort
        logger.warning("skill_type_proposal_audit_failed", extra={"error": str(exc)})


def _notify_decision(proposal: dict, *, event_type: str, data: dict, tenant_id: str) -> None:
    """Fire-and-forget FPTChat notification to the proposer on approve/reject.

    Only sends when the proposal carries a ``proposed_by_email`` (stamped at
    propose time). Pre-change proposals have none → log ``no_recipient`` and
    skip. ``notify()`` already swallows its own exceptions; we wrap defensively
    so the decision succeeds even if notify ever raised.

    SCOPE: external FPTChat path only. The in-app inbox channel has no backing
    surface (table/feed/bell) so it is intentionally DEFERRED here — not half-built.
    """
    recipient = proposal.get("proposed_by_email")
    if not recipient:
        logger.info("skill_type_proposal_notify_no_recipient",
                    extra={"event_type": event_type, "proposal_id": proposal.get("id")})
        return
    try:
        from ..notifications.service import notify, NotificationEvent
        notify(NotificationEvent(
            event_type=event_type,
            data=data,
            recipients=[recipient],
            chain_id=tenant_id or "",
            trace_id=str(proposal.get("id") or ""),
        ))
    except Exception as exc:  # pragma: no cover - defensive; notify already swallows
        logger.warning("skill_type_proposal_notify_failed",
                       extra={"event_type": event_type, "error": str(exc)})


# Read = authoring roles (a proposer must see their own proposal's status) plus
# the reviewers — see permission ``skill_type.list``. Deny-by-default:
# finance.auditor / workflow.publisher get no read here.


@router.get("")
async def list_skill_type_proposals(
    status: str | None = None, p: Principal = Depends(require_permission("skill_type.list")),
) -> list[dict]:
    """List proposals, optionally filtered by status, scoped to the caller's tenant."""
    items = proposals_store.list_proposals(status=status)
    return [pr for pr in items if _visible_to(p, pr)]


@router.post("")
@canonical_errors("VALIDATION_ERROR", "PROPOSAL_INVALID")
async def propose_skill_type(
    body: ProposeBody, p: Principal = Depends(require_permission("skill_type.propose")),
) -> dict:
    """Propose a new worker type. Stamps the proposer's tenant from their identity."""
    proposed_id = (body.proposed_id or "").strip()
    if not proposed_id:
        from .error_models import ValidationIssue
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="ID đề xuất là bắt buộc.",
            detail_en="The proposal ID is required.",
            resolution="Nhập ID cho loại worker mới cần đề xuất.",
            resolution_en="Enter an ID for the new worker type being proposed.",
            scope="worker_proposal", phase="proposal",
            phase_label="Đề xuất loại worker", phase_label_en="Propose worker type",
            step_name="Nhập thông tin đề xuất", step_name_en="Enter proposal details",
            step_task="Điền đầy đủ thông tin đề xuất.",
            step_task_en="Fill in all proposal details.",
            field="proposed_id",
            errors=[ValidationIssue(code="REQUIRED_FIELD", detail="ID đề xuất là bắt buộc.", pointer="/proposed_id",
                                    location={"scope": "worker_proposal", "phase": "proposal", "field": "proposed_id"})],
        )
    try:
        proposal = proposals_store.propose_type(
            proposed_id=proposed_id,
            reason=body.reason,
            suggested_config_schema=body.suggested_config_schema,
            proposed_by=p.username,
            tenant_id=tenant_of(p),
        )
    except ValueError as exc:
        raise workflow_problem(
            "PROPOSAL_INVALID",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Kiểm tra ID đề xuất: không được trùng với loại đang chờ duyệt hoặc đã tồn tại.",
            resolution_en="Check the proposal ID: it must not duplicate a pending or existing type.",
            scope="worker_proposal", phase="proposal",
            phase_label="Đề xuất loại worker", phase_label_en="Propose worker type",
            step_name="Nhập thông tin đề xuất", step_name_en="Enter proposal details",
            step_task="Chọn ID duy nhất cho loại worker mới.",
            step_task_en="Choose a unique ID for the new worker type.",
            field="proposed_id",
        )
    if p.email:
        proposal["proposed_by_email"] = p.email
        proposals_store._get_store().save(proposal)
    return proposal


def _load_or_404(proposal_id: str, p: Principal) -> dict:
    for pr in proposals_store.list_proposals():
        if pr["id"] == proposal_id:
            if not _visible_to(p, pr):
                raise workflow_problem(
                    "PROPOSAL_NOT_FOUND",
                    detail="Đề xuất không tìm thấy.",
                    detail_en="Proposal not found.",
                    resolution="Kiểm tra lại ID đề xuất.",
                    resolution_en="Check the proposal ID.",
                    scope="worker_proposal", phase="proposal",
                    phase_label="Quản lý đề xuất", phase_label_en="Proposal management",
                    step_name="Tìm đề xuất", step_name_en="Find proposal",
                    step_task="Xác minh ID đề xuất tồn tại.",
                    step_task_en="Verify the proposal ID exists.",
                    resource_id=proposal_id,
                )
            return pr
    raise workflow_problem(
        "PROPOSAL_NOT_FOUND",
        detail="Đề xuất không tìm thấy.",
        detail_en="Proposal not found.",
        resolution="Kiểm tra lại ID đề xuất.",
        resolution_en="Check the proposal ID.",
        scope="worker_proposal", phase="proposal",
        phase_label="Quản lý đề xuất", phase_label_en="Proposal management",
        step_name="Tìm đề xuất", step_name_en="Find proposal",
        step_task="Xác minh ID đề xuất tồn tại.",
        step_task_en="Verify the proposal ID exists.",
        resource_id=proposal_id,
    )


def _existing_skill_type(proposed_id: str) -> dict | None:
    """The current registered skill_type this proposal would supersede, or None if
    the id is brand-new. Only the diff-relevant facets are surfaced."""
    try:
        t = get_skill_type(proposed_id)
    except KeyError:
        return None
    return {
        "display_name": t.get("display_name"),
        "config_schema": t.get("config_schema"),
        "delegation_level": int(t.get("delegation_level", 0)),
        "default_tools": list(t.get("default_tools") or []),
    }


@router.get("/{proposal_id}")
async def get_skill_type_proposal(
    proposal_id: str, p: Principal = Depends(require_permission("skill_type.list")),
) -> dict:
    """Reviewer diff view: the proposal plus the existing skill_type it would
    supersede (``null`` for a brand-new id). Tenant-scoped via ``_load_or_404``."""
    proposal = _load_or_404(proposal_id, p)
    return {"proposal": proposal, "existing_skill_type": _existing_skill_type(proposal["proposed_id"])}


@router.patch("/{proposal_id}")
@canonical_errors("PROPOSAL_NOT_FOUND", "PROPOSAL_NOT_OWNER", "PROPOSAL_INVALID", "PROPOSAL_NOT_PENDING")
async def edit_skill_type_proposal(
    proposal_id: str, body: EditBody,
    p: Principal = Depends(require_permission("skill_type.propose")),
) -> dict:
    """Owner-edit a pending proposal (reason + config schema only). proposed_id is
    immutable. 403 if the caller is not the proposer; 409 if not pending."""
    proposal = _load_or_404(proposal_id, p)
    _require_owner(p, proposal)
    if body.suggested_config_schema is not None:
        try:
            proposals_store._validate_config_schema(body.suggested_config_schema)
        except ValueError as exc:
            raise workflow_problem(
                "PROPOSAL_INVALID",
                detail=str(exc),
                detail_en=str(exc),
                resolution="Sửa JSON schema theo định dạng hợp lệ.",
                resolution_en="Correct the JSON schema to a valid format.",
                scope="worker_proposal", phase="proposal",
                phase_label="Chỉnh sửa đề xuất", phase_label_en="Edit proposal",
                step_name="Cập nhật schema", step_name_en="Update schema",
                step_task="Nhập cấu hình schema hợp lệ.",
                step_task_en="Enter a valid configuration schema.",
                resource_id=proposal_id, field="suggested_config_schema",
            )
    try:
        return proposals_store.edit_proposal(
            proposal_id, by=p.username,
            reason=body.reason, suggested_config_schema=body.suggested_config_schema,
        )
    except ValueError as exc:
        raise workflow_problem(
            "PROPOSAL_NOT_PENDING",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Chỉ có thể chỉnh sửa đề xuất đang ở trạng thái chờ duyệt.",
            resolution_en="Only pending proposals can be edited.",
            scope="worker_proposal", phase="proposal",
            phase_label="Chỉnh sửa đề xuất", phase_label_en="Edit proposal",
            step_name="Kiểm tra trạng thái", step_name_en="Status check",
            step_task="Xác minh đề xuất đang chờ duyệt.",
            step_task_en="Verify the proposal is pending.",
            resource_id=proposal_id,
        )
    except KeyError:
        raise workflow_problem(
            "PROPOSAL_NOT_FOUND",
            detail="Đề xuất không tìm thấy.",
            detail_en="Proposal not found.",
            resolution="Kiểm tra lại ID đề xuất.",
            resolution_en="Check the proposal ID.",
            scope="worker_proposal", phase="proposal",
            phase_label="Chỉnh sửa đề xuất", phase_label_en="Edit proposal",
            step_name="Tìm đề xuất", step_name_en="Find proposal",
            step_task="Xác minh ID đề xuất.",
            step_task_en="Verify the proposal ID.",
            resource_id=proposal_id,
        )


@router.post("/{proposal_id}/withdraw")
@canonical_errors("PROPOSAL_NOT_FOUND", "PROPOSAL_NOT_OWNER", "PROPOSAL_NOT_PENDING")
async def withdraw_skill_type_proposal(
    proposal_id: str, p: Principal = Depends(require_permission("skill_type.propose")),
) -> dict:
    """Owner-withdraw a pending proposal."""
    proposal = _load_or_404(proposal_id, p)
    _require_owner(p, proposal)
    try:
        result = proposals_store.withdraw_proposal(proposal_id, by=p.username)
    except ValueError as exc:
        raise workflow_problem(
            "PROPOSAL_NOT_PENDING",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Chỉ có thể rút đề xuất đang ở trạng thái chờ duyệt.",
            resolution_en="Only pending proposals can be withdrawn.",
            scope="worker_proposal", phase="proposal",
            phase_label="Rút đề xuất", phase_label_en="Withdraw proposal",
            step_name="Kiểm tra trạng thái", step_name_en="Status check",
            step_task="Xác minh đề xuất đang chờ duyệt.",
            step_task_en="Verify the proposal is pending.",
            resource_id=proposal_id,
        )
    except KeyError:
        raise workflow_problem(
            "PROPOSAL_NOT_FOUND",
            detail="Đề xuất không tìm thấy.",
            detail_en="Proposal not found.",
            resolution="Kiểm tra lại ID đề xuất.",
            resolution_en="Check the proposal ID.",
            scope="worker_proposal", phase="proposal",
            phase_label="Rút đề xuất", phase_label_en="Withdraw proposal",
            step_name="Tìm đề xuất", step_name_en="Find proposal",
            step_task="Xác minh ID đề xuất.",
            step_task_en="Verify the proposal ID.",
            resource_id=proposal_id,
        )
    _audit(proposal_id, result.get("tenant_id", ""), p.username,
           "skill_type_proposal.withdrawn", before_state=proposal, after_state=result)
    return result


@router.post("/{proposal_id}/approve")
@canonical_errors("PROPOSAL_NOT_FOUND", "PROPOSAL_NOT_PENDING")
async def approve_skill_type_proposal(
    proposal_id: str, p: Principal = Depends(require_permission("skill_type.review")),
) -> dict:
    """Approve a pending proposal and register the new worker type."""
    before = _load_or_404(proposal_id, p)
    try:
        result = proposals_store.approve_proposal(proposal_id, approved_by=p.username)
    except ValueError as exc:
        raise workflow_problem(
            "PROPOSAL_NOT_PENDING",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Chỉ có thể duyệt đề xuất đang ở trạng thái chờ duyệt.",
            resolution_en="Only pending proposals can be approved.",
            scope="worker_proposal", phase="proposal",
            phase_label="Duyệt đề xuất", phase_label_en="Approve proposal",
            step_name="Kiểm tra trạng thái", step_name_en="Status check",
            step_task="Xác minh đề xuất đang chờ duyệt.",
            step_task_en="Verify the proposal is pending.",
            resource_id=proposal_id,
        )
    except KeyError:
        raise workflow_problem(
            "PROPOSAL_NOT_FOUND",
            detail="Đề xuất không tìm thấy.",
            detail_en="Proposal not found.",
            resolution="Kiểm tra lại ID đề xuất.",
            resolution_en="Check the proposal ID.",
            scope="worker_proposal", phase="proposal",
            phase_label="Duyệt đề xuất", phase_label_en="Approve proposal",
            step_name="Tìm đề xuất", step_name_en="Find proposal",
            step_task="Xác minh ID đề xuất.",
            step_task_en="Verify the proposal ID.",
            resource_id=proposal_id,
        )
    tenant_id = result.get("tenant_id", "")
    _audit(proposal_id, tenant_id, p.username, "skill_type_proposal.approved",
           before_state=before, after_state=result)
    _notify_decision(
        result, event_type="skill_type_proposal_approved",
        data={"proposed_id": result["proposed_id"], "reason": result.get("reason", ""),
              "decided_by": p.username},
        tenant_id=tenant_id,
    )
    return result


@router.post("/{proposal_id}/reject")
@canonical_errors("VALIDATION_ERROR", "PROPOSAL_NOT_FOUND", "PROPOSAL_NOT_PENDING")
async def reject_skill_type_proposal(
    proposal_id: str, body: RejectBody,
    p: Principal = Depends(require_permission("skill_type.review")),
) -> dict:
    """Reject a pending proposal with a reason."""
    reason = (body.reason or "").strip()
    if not reason:
        from .error_models import ValidationIssue
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Lý do từ chối là bắt buộc.",
            detail_en="A rejection reason is required.",
            resolution="Nhập lý do từ chối đề xuất.",
            resolution_en="Enter a reason for rejecting the proposal.",
            scope="worker_proposal", phase="proposal",
            phase_label="Từ chối đề xuất", phase_label_en="Reject proposal",
            step_name="Nhập lý do", step_name_en="Enter reason",
            step_task="Điền lý do từ chối đề xuất.",
            step_task_en="Fill in the rejection reason.",
            field="reason",
            errors=[ValidationIssue(code="REQUIRED_FIELD", detail="Lý do từ chối là bắt buộc.", pointer="/reason",
                                    location={"scope": "worker_proposal", "phase": "proposal", "field": "reason"})],
        )
    before = _load_or_404(proposal_id, p)
    try:
        result = proposals_store.reject_proposal(proposal_id, rejected_by=p.username, reason=reason)
    except ValueError as exc:
        raise workflow_problem(
            "PROPOSAL_NOT_PENDING",
            detail=str(exc),
            detail_en=str(exc),
            resolution="Chỉ có thể từ chối đề xuất đang ở trạng thái chờ duyệt.",
            resolution_en="Only pending proposals can be rejected.",
            scope="worker_proposal", phase="proposal",
            phase_label="Từ chối đề xuất", phase_label_en="Reject proposal",
            step_name="Kiểm tra trạng thái", step_name_en="Status check",
            step_task="Xác minh đề xuất đang chờ duyệt.",
            step_task_en="Verify the proposal is pending.",
            resource_id=proposal_id,
        )
    except KeyError:
        raise workflow_problem(
            "PROPOSAL_NOT_FOUND",
            detail="Đề xuất không tìm thấy.",
            detail_en="Proposal not found.",
            resolution="Kiểm tra lại ID đề xuất.",
            resolution_en="Check the proposal ID.",
            scope="worker_proposal", phase="proposal",
            phase_label="Từ chối đề xuất", phase_label_en="Reject proposal",
            step_name="Tìm đề xuất", step_name_en="Find proposal",
            step_task="Xác minh ID đề xuất.",
            step_task_en="Verify the proposal ID.",
            resource_id=proposal_id,
        )
    tenant_id = result.get("tenant_id", "")
    _audit(proposal_id, tenant_id, p.username, "skill_type_proposal.rejected",
           before_state=before, after_state=result)
    _notify_decision(
        result, event_type="skill_type_proposal_rejected",
        data={"proposed_id": result["proposed_id"], "rejection_reason": reason,
              "decided_by": p.username},
        tenant_id=tenant_id,
    )
    return result
