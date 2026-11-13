"""``GET/PUT /workflows/{workflow_id}/auto-approve[/{step_id}]`` — "Tự duyệt bước này từ
lần sau" (spec auto-approve-and-access-confirmation R-A1..R-A3, R-A7; runtime rule store
``services/runtime/approval_auto_rules.py``).

* GET — anyone who can see the workflow in their tenant: every approval step with whether
  it is eligible (R-A7) and the live rule on it (who turned it on, when, its status and
  the attention reason) — R-A3: the enabler is shown so people know whom to ask.
* PUT ``{"enabled": true}`` — the caller must hold ``approvals.decide`` AND pass
  ``membership.may_decide`` for the workflow's digital worker WITHOUT the admin bypass
  (R-A2 — the run-time re-check has none either); the step must be eligible (R-A7:
  flagged ``auto_approve_allowed``, no ``editable_inputs``; else 422). Re-enabling a
  ``needs_attention`` rule re-stamps it to the caller. ``{"enabled": false}`` — the enabler or an admin. Audit
  ``approval.auto_rule.enabled`` / ``approval.auto_rule.disabled``.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from .auth import Principal, current_principal, require_permission, tenant_of

router = APIRouter(tags=["approvals"])


class AutoApprovePut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


def _store():
    from .app import get_store
    return get_store()


def _workflow(p: Principal, workflow_id: str) -> dict:
    from ._workflows_lifecycle_state import WorkflowNotFound, _load

    try:
        return _load(_store(), tenant_of(p), workflow_id, is_admin=bool(p.is_admin))
    except WorkflowNotFound as exc:
        raise HTTPException(404, "workflow not found") from exc


def _rule_view(rule: dict | None, p: Principal) -> dict | None:
    from ..runtime.workers.membership import is_admin

    if not rule:
        return None
    return {"enabled_by": rule["enabled_by"],
            "enabled_at": rule["enabled_at"].isoformat() if rule.get("enabled_at") else None,
            "status": rule["status"], "attention_reason": rule.get("attention_reason"),
            "can_disable": rule["enabled_by"] == p.username or is_admin(p)}


def _steps_view(conn, wf: dict, p: Principal) -> list[dict[str, Any]]:
    from ..runtime import approval_auto_rules as rules

    definition = wf.get("definition_json") or {}
    tenant, wf_id = str(wf.get("tenant_id") or ""), str(wf["id"])
    live = {r["step_id"]: r for r in rules.live_rules(conn, tenant_id=tenant,
                                                      workflow_id=wf_id)}
    out = []
    for step in rules.approval_steps(definition):
        sid = str(step.get("id"))
        refusal = rules.step_refusal(definition, sid)
        out.append({"step_id": sid, "title": step.get("title") or sid,
                    "eligible": refusal is None, "refusal": refusal,
                    "rule": _rule_view(live.get(sid), p)})
    return out


@router.get("/workflows/{workflow_id}/auto-approve")
async def list_auto_approve(workflow_id: str,
                            p: Principal = Depends(current_principal)) -> dict:
    wf = _workflow(p, workflow_id)
    with _store()._conn() as conn:  # noqa: SLF001 - runtime store boundary
        return {"workflow_id": workflow_id, "steps": _steps_view(conn, wf, p)}


def _denied(detail: str, detail_en: str, step_id: str, reason: str):
    from .errors import workflow_problem

    return workflow_problem(
        "PERMISSION_DENIED", detail=detail, detail_en=detail_en, scope="approvals",
        phase="approval", resource_id=step_id, extensions={"reason": reason})


@router.put("/workflows/{workflow_id}/auto-approve/{step_id}")
async def put_auto_approve(workflow_id: str, step_id: str, body: AutoApprovePut,
                           p: Principal = Depends(require_permission("approvals.decide"))
                           ) -> dict:
    from ..runtime import approval_auto_rules as rules
    from ..runtime.workers.membership import is_admin, may_decide

    wf = _workflow(p, workflow_id)
    store = _store()
    tenant = str(wf.get("tenant_id") or tenant_of(p))
    definition = wf.get("definition_json") or {}
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        if not body.enabled:
            rule = rules.live_rule(conn, tenant_id=tenant, workflow_id=workflow_id,
                                   step_id=step_id)
            if rule and rule["enabled_by"] != p.username and not is_admin(p):
                raise _denied("Chỉ người đã bật hoặc quản trị mới tắt được tự duyệt.",
                              "Only the person who turned it on or an admin can turn it off.",
                              step_id, "not_enabler")
            if rule:
                rules.disable(conn, tenant_id=tenant, workflow_id=workflow_id,
                              step_id=step_id, by=p.username)
                event = "approval.auto_rule.disabled"
            else:
                event = None
        else:
            refusal = rules.step_refusal(definition, step_id)
            if refusal:
                from .errors import workflow_problem
                raise workflow_problem(
                    "VALIDATION_ERROR", scope="approvals", phase="approval",
                    detail="Bước này không bật tự duyệt được.",
                    detail_en="This step cannot be auto-approved.",
                    resource_id=step_id, extensions={"reason": refusal})
            # Same check the run applies (no admin bypass): an admin who is not an
            # assigned approver is refused HERE, not flagged needs_attention later.
            decision = may_decide(store, rules.enabler_of(p),
                                  worker_id=str(wf.get("worker_id") or "") or None)
            if not decision.allowed:
                raise _denied("Chỉ người duyệt phiếu của nhân viên số này mới bật được "
                              "tự duyệt.", "Only an approver of this digital worker can "
                              "turn auto-approve on.", step_id, decision.via)
            # R-8 (approver-executor-split): the rule decides AS the enabler, so the
            # enabler must hold the step's approver_role like a decider would.
            from .routes_approvals import approver_role_required
            step = next((s for s in rules.approval_steps(definition)
                         if str(s.get("id")) == step_id), {})
            required = approver_role_required(
                {"approver_role": step.get("approver_role")}, p, via=decision.via)
            if required:
                raise _denied(f"Chỉ người có vai trò '{required}' mới bật được tự duyệt.",
                              f"Only a holder of the '{required}' role can turn "
                              "auto-approve on.", step_id, "approver_role_required")
            rules.enable(conn, tenant_id=tenant, workflow_id=workflow_id, step_id=step_id,
                         by=p.username, departments=getattr(p, "departments", ()) or ())
            event = "approval.auto_rule.enabled"
        steps = _steps_view(conn, wf, p)
    if event:
        store.audit(event_type=event, actor=p.username, tenant_id=tenant,
                    payload={"workflow_id": workflow_id, "step_id": step_id})
    return {"workflow_id": workflow_id, "steps": steps}
