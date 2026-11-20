"""Admin API for the auto-approval policy of approval steps (spec approval-policy-admin
R-1, R-3, R-5, R-7, R-8, R-10, R-11) — "Tự duyệt" ``/admin/auto-approval`` and "Nhật ký tự
duyệt" ``/admin/auto-approval-log``.

  - ``GET /admin/auto-approval/steps`` — the generated catalog: digital worker → flow →
    approval step, per tenant the instance, who each gated write acts as and the policy
    (``runtime.approval_step_catalog``).
  - ``PUT /admin/auto-approval/steps/{flow_key}/{step_id}`` — ``{tenants, mode, fallback,
    confirm_own_pat}``: the same mode for every ticked tenant, ONE transaction
    (``approval_step_policy.set_policies``); nothing is written on any refusal. Audit
    ``approval.step_policy.changed`` per tenant.
  - ``GET /admin/auto-approval/log`` — ``kind=changes|decisions`` + filters, cursor paged
    (``runtime.approval_step_log``).

Logic lives in the runtime modules; this module is auth + error mapping (the shape of
``routes_admin_pack_tables``). SECURITY: deny-by-default — every route requires
``auto_approval.admin`` (platform admin, cross-tenant). Mounted through
``routes_admin_flags.router``.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from ._admin_helpers import normalize_tenant_slug_or_problem
from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem

router = APIRouter(tags=["admin-auto-approval"])

_PERM = "auto_approval.admin"
_SCOPE = dict(scope="admin_auto_approval", phase="admin",
              phase_label="Tự duyệt", phase_label_en="Auto-approval")
_NOTHING = "Chưa có gì được lưu."


def _get_store():
    from .app import get_store
    return get_store()


class StepPolicyWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenants: list[str] = Field(min_length=1, max_length=50)
    mode: Literal["require", "auto", "inherit_parent"]
    fallback: Literal["require", "auto"] | None = None
    confirm_own_pat: bool = False
    # #2364 (ADR-0109): let the run's INITIATOR decide this step's approvals. None = keep the
    # step's current setting (default off).
    initiator_may_decide: bool | None = None


def _refused(reason: str, detail: str, detail_en: str, step_id: str,
             tenants: dict[str, str] | None = None):
    ext: dict = {"reason": reason}
    if tenants:
        ext["tenants"] = tenants
    return workflow_problem(
        "VALIDATION_ERROR", detail=f"{detail} {_NOTHING}",
        detail_en=f"{detail_en} Nothing was saved.", resource_id=step_id,
        extensions=ext, **_SCOPE)


@router.get("/admin/auto-approval/steps")
async def list_auto_approval_steps(p: Principal = Depends(require_permission(_PERM))) -> dict:
    """Every approval step of every published flow, with its policy per tenant."""
    from ..runtime.approval_step_catalog import catalog

    return catalog(_get_store())


def _checks(store, conn, p: Principal, body: StepPolicyWrite, insts: dict, tenants: list[str],
            step_id: str) -> tuple[dict[str, str], bool]:
    """R-5 / R-7 per tenant; returns ``(fingerprints, uses_own_pat)`` or raises."""
    from ..runtime import approval_auto_rules as shared
    from ..runtime import approval_step_policy as policy
    from .routes_approvals import approver_role_required

    fingerprints: dict[str, str] = {}
    pat_tenants: list[str] = []
    for tenant in tenants:
        definition = insts[tenant]["definition"]
        refusal = shared.step_refusal(definition, step_id)
        if refusal == shared.NOT_APPROVAL or (refusal and body.mode != policy.REQUIRE):
            raise _refused(refusal, "Bước này không đặt tự duyệt được.",
                           "This step cannot be auto-approved.", step_id, {tenant: refusal})
        fingerprints[tenant] = policy.step_fingerprint(definition, step_id) or ""
        if policy.uses_admin_pat(body.mode, body.fallback) and shared._approver_pat_servers(
                conn, tenant_id=tenant, workflow_id=insts[tenant]["workflow_id"],
                definition=definition, step_id=step_id):
            pat_tenants.append(tenant)
    if pat_tenants and not body.confirm_own_pat:
        raise _refused(policy.CONFIRM_OWN_PAT_REQUIRED,
                       "Bước này ghi bằng mã truy cập (PAT) của bạn: hãy xác nhận "
                       "\"Ghi bằng PAT của bạn\".",
                       "This step writes with your own PAT: confirm \"Write with your PAT\".",
                       step_id)
    bad: dict[str, str] = {}
    for tenant in pat_tenants:
        inst = insts[tenant]
        reason = policy.admin_refusal(store, conn, principal=p, tenant_id=tenant,
                                      workflow_id=inst["workflow_id"],
                                      definition=inst["definition"], step_id=step_id)
        card = next((s for s in shared.approval_steps(inst["definition"])
                     if str(s.get("id")) == step_id), {})
        if not reason and approver_role_required({"approver_role": card.get("approver_role")},
                                                 p):
            reason = "approver_role_required"
        if reason:
            bad[tenant] = reason
    if bad:
        raise _refused("admin_not_eligible", "Bạn chưa đứng tên được cho bước này ở một số "
                       "chuỗi (xem lý do từng chuỗi).", "You cannot stand behind this step in "
                       "some tenants (see the reason per tenant).", step_id, bad)
    return fingerprints, bool(pat_tenants)


@router.put("/admin/auto-approval/steps/{flow_key}/{step_id}")
@canonical_errors("VALIDATION_ERROR")
async def put_auto_approval_step(flow_key: str, step_id: str, body: StepPolicyWrite,
                                 p: Principal = Depends(require_permission(_PERM))) -> dict:
    """Set the same mode for every ticked tenant (all or nothing); returns the step."""
    from ..runtime import approval_step_catalog as cat
    from ..runtime import approval_step_policy as policy

    tenants = list(dict.fromkeys(normalize_tenant_slug_or_problem(t) for t in body.tenants))
    try:
        policy.check_mode(body.mode, body.fallback)
    except policy.PolicyError as exc:
        raise _refused(exc.reason, "Chế độ dự phòng chỉ dùng với \"Theo người duyệt quy "
                       "trình cha\" và bắt buộc ở chế độ đó.", "A fallback is required with "
                       "inherit_parent and forbidden otherwise.", step_id) from None
    store = _get_store()
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        insts = {i["tenant_id"]: i for i in cat.instances(conn, flow_key=flow_key)}
        missing = {t: "not_installed" for t in tenants if t not in insts}
        if missing:
            raise _refused("not_installed", "Quy trình chưa được cài ở chuỗi đã chọn.",
                           "The flow is not installed in a selected tenant.", step_id, missing)
        fingerprints, own_pat = _checks(store, conn, p, body, insts, tenants, step_id)
        rows = policy.set_policies(
            conn, tenants=tenants, flow_key=flow_key, step_id=step_id, mode=body.mode,
            fallback=body.fallback, fingerprints=fingerprints,
            uses_own_pat=own_pat and body.confirm_own_pat, by=p.username,
            departments=getattr(p, "departments", ()) or (),
            initiator_may_decide=body.initiator_may_decide)
        view = cat.step_view(conn, flow_key=flow_key, step_id=step_id)
    for row in rows:
        store.audit(event_type="approval.step_policy.changed", actor=p.username,
                    tenant_id=row["tenant_id"],
                    payload={"policy_id": row["id"], "flow_key": flow_key, "step_id": step_id,
                             "mode": row["mode"], "fallback": row["fallback"],
                             "previous_mode": row["previous_mode"],
                             "initiator_may_decide": row["initiator_may_decide"]})
        if row["initiator_may_decide"] != row["previous_initiator_may_decide"]:
            store.audit(event_type=policy.EVENT_SELF_DECISION_SET, actor=p.username,
                        tenant_id=row["tenant_id"],
                        payload={"policy_id": row["id"], "flow_key": flow_key,
                                 "step_id": step_id,
                                 "initiator_may_decide": row["initiator_may_decide"]})
    return view or {}


@router.get("/admin/auto-approval/log")
@canonical_errors("VALIDATION_ERROR")
async def get_auto_approval_log(
    kind: Literal["changes", "decisions"] = Query("changes"),
    flow_key: str | None = Query(None, max_length=200),
    tenant_id: str | None = Query(None),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    cursor: str | None = Query(None, max_length=500),
    limit: int = Query(50, ge=1, le=200),
    p: Principal = Depends(require_permission(_PERM)),
) -> dict:
    """Mode changes or auto decisions, newest first (``items/next_cursor/has_more``)."""
    from ..runtime import approval_step_log as log

    tenant = normalize_tenant_slug_or_problem(tenant_id) if tenant_id else None
    try:
        return log.read_log(_get_store(), kind=kind, flow_key=flow_key or None,
                            tenant_id=tenant, date_from=date_from, date_to=date_to,
                            cursor=cursor or None, limit=limit)
    except log.LogQueryError as exc:
        raise workflow_problem(
            "VALIDATION_ERROR", detail=f"Bộ lọc nhật ký không hợp lệ ({exc.field}).",
            detail_en=f"Invalid log filter ({exc.field}).",
            resolution="Tải lại trang rồi chọn lại bộ lọc.",
            resolution_en="Reload the page and pick the filters again.",
            field=exc.field, **_SCOPE) from None
