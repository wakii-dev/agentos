"""Approvals — /approvals, /approvals/{id}/decide routes.

Extracted from app.py (P7a, mechanical behavior-preserving move). The shared
signal-delivery helpers (``_deliver_approval_signal`` / ``_signal_workflow_approve``)
and the background reconciler stay in app.py — they are referenced by the lifespan
reconciler and pinned by app-level tests — and are lazy-imported here at call time
(avoids the app↔router import cycle). The SSE ``/approvals/stream`` endpoint lives
in routes_streams.py.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, field_validator

from .auth import Principal, bearer, current_principal, require_permission, tenant_of
from ._approval_run_ended import refuse_if_run_ended
from ._approval_actor_ready import refuse_card_if_actor_not_ready, refuse_if_actor_not_ready
from ._approval_filters import QueryList, approval_facets, parse_filter_params
from ._approval_list import read_list
from ._approval_page import PageLimit, parse_states
from ._approval_visibility import only_assigned, scoped_inbox

logger = logging.getLogger("agentos.api.routes_approvals")

router = APIRouter(tags=["approvals"])
# The files a card says approving will attach (spec run-form-inputs-image-preview R-6).
from .routes_approval_files import router as _approval_files_router  # noqa: E402

router.include_router(_approval_files_router)


def _get_store():
    from .app import get_store
    return get_store()


def _visible_rows(store, p: Principal, status: str | None) -> list[dict]:
    """The approvals ``p`` may see, before any filter/enrichment (list + facets share it)."""
    tenant = None if p.is_admin else tenant_of(p)  # hard tenant isolation, fail-closed
    from . import _approval_cross_tenant as xt  # cross-tenant-person-pat R-10
    rows = xt.merge(store.list_approvals(status=status, tenant_id=tenant),
                    xt.assigned_elsewhere(store, p, status=status, home=tenant))
    return scoped_inbox(store, p, rows, lambda pending: _only_assigned(pending, p))


@router.get("/approvals")
async def list_approvals(
        status: str | None = None, p: Principal = Depends(current_principal),
        priority: QueryList = None, project: QueryList = None, sort: str | None = None,
        decided_by: QueryList = None, created_from: str | None = None,
        created_to: str | None = None, ticket: str | None = None,
        state: QueryList = None, limit: PageLimit = None,
        cursor: str | None = None,
        creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> list[dict] | dict:
    """No ``limit`` ⇒ the whole visible list (array, as before); ``limit`` ⇒ one page
    ``{items, next_cursor}`` (approvals-pagination-expiry R-5/R-9). Pipeline: ``_approval_list``."""
    f = parse_filter_params(priority=priority, project=project, decided_by=decided_by, sort=sort,
                            created_from=created_from, created_to=created_to, ticket=ticket)
    states = parse_states(state, cursor)
    store = _get_store()
    return await read_list(store, p, _visible_rows(store, p, status), f=f, states=states,
                           limit=limit, cursor=cursor, token=getattr(creds, "credentials", None))


@router.get("/approvals/facets")
async def approval_facet_options(status: str | None = None,
                                 p: Principal = Depends(current_principal)) -> dict:
    return approval_facets(_visible_rows(_get_store(), p, status))  # R-13: the list's rows


def _only_assigned(rows: list[dict], p: Principal) -> list[dict]:
    """O-4 / R-9 / R-21 read filter (``_approval_visibility.only_assigned``)."""
    return only_assigned(_get_store(), rows, p)


class ApprovalDecision(BaseModel):
    status: str
    comment: str | None = None
    reason_category: str | None = None
    reason_note: str | None = None
    # access-request-chat-self-service R-10: {input: new value}, only inputs the approval
    # step declares in ``editable_inputs``; refused with ``rejected`` (422).
    amendments: dict[str, str] | None = None
    prefilled: list[str] | None = Field(default=None, max_length=8000)  # approval-card-prefill R-8

    @field_validator("amendments")
    @classmethod
    def _bounded(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        from ..runtime.approval_amendments import MAX_AMENDMENTS_ABSOLUTE

        if value is not None and len(value) > MAX_AMENDMENTS_ABSOLUTE:
            raise ValueError(f"at most {MAX_AMENDMENTS_ABSOLUTE} amendments")
        return value


def _assert_not_initiator(store, run_id: str, p: Principal, approval_id: str,
                          appr: dict | None = None) -> None:
    """Separation of duties (TD-0465): the person who STARTED a run may not decide
    its approval barrier. Role-based routing alone let ``platform.admin`` — which
    holds both ``runs.trigger`` and ``approvals.decide`` — open a request and then
    approve it. Fail-closed, no bypass flag, admin included. Also guards the
    terminal re-delivery path: a requester must not be able to write a decision row
    there either. A run with no recorded initiator (legacy/system-started) has no
    requester to separate from, so it keeps the role-based behaviour."""
    run = store.get_run(run_id) or {}
    initiator = str(run.get("initiator") or "").strip()
    if initiator and initiator == str(p.username or "").strip():
        from ..runtime.approval_step_policy import approval_self_decision as allowed
        if appr is not None and allowed(store, appr):  # #2364 ADR-0109; role needed even by admin
            _assert_approver_role(appr, p, via="", approval_id=approval_id, strict=True)
            return
        from .errors import workflow_problem
        raise workflow_problem(
            "APPROVAL_SELF_DECISION",
            detail="Bạn là người tạo yêu cầu này nên không thể tự duyệt.",
            detail_en="You started this request, so you cannot decide its approval.",
            resolution="Nhờ người duyệt khác trong đơn vị xử lý phiếu này.",
            resolution_en="Ask another approver in your unit to decide it.",
            scope="approvals", phase="approval",
            resource_id=approval_id,
            extensions={"reason": "self_approval_forbidden"})


def _assert_assigned_approver(store, run_id: str, p: Principal,
                              approval_id: str, assigned_sub: str | None = None) -> str:
    """Spec O-4: an L3+ step goes to the owning worker's ASSIGNED approver.

    When the digital worker that owns the run has ``approver`` assignments, holding
    the ``approvals.decide`` ROLE is explicitly NOT enough — that is the whole point
    of the outcome: "Bước L3+ của An Đối Soát đi tới người duyệt được giao của nhân
    viên số đó (không còn theo role chung)". With no assignments (or no owning
    worker) the role-based behaviour is unchanged, so existing approvals keep
    working.

    ``platform.admin`` bypasses the ASSIGNMENT check, as it does at the tenant gate
    above: locking every admin out of a stuck approval is an operational hazard, and
    an admin decision is still audited. It does NOT bypass
    :func:`_assert_not_initiator` — separation of duties has no admin escape hatch
    (TD-0465), and that gate runs independently. Returns the allowing branch
    (``membership.Decision.via``) for :func:`_assert_approver_role`.
    """
    from ..runtime.workers.membership import may_decide

    decision = may_decide(store, p, run_id=run_id, assigned_sub=assigned_sub)  # R-9 first
    if decision.allowed:
        return decision.via
    from .errors import workflow_problem
    raise workflow_problem(
        "PERMISSION_DENIED",
        detail=(decision.reason
                or "Phiếu này thuộc người duyệt được giao của nhân viên số."),
        detail_en=("This request belongs to the assigned approver of the digital "
                   "worker that owns the run."),
        resolution="Nhờ người duyệt được giao của nhân viên số xử lý phiếu này.",
        resolution_en="Ask the worker's assigned approver to decide it.",
        scope="approvals", phase="approval",
        resource_id=approval_id,
        extensions={"reason": decision.via, "worker_id": decision.worker_id})


# ``membership.may_decide`` branches that already name THIS principal as a decider of
# this approval: admin, or an O-4 assigned approver (a stricter, identity-level grant).
_ROLE_GATE_EXEMPT_VIAS = frozenset({"admin", "assigned_approver", "assigned_sub"})


def approver_role_required(appr: dict, p: Principal, *, via: str = "",
                           strict: bool = False) -> str:
    """The ``approver_role`` ``p`` lacks to decide ``appr``; ``""`` when allowed.

    Spec approver-executor-split R-8 / D-6 (OQ-1: every workflow): holding the
    ``approvals.decide`` permission is not enough — a ``finance.approver`` must not
    decide an AMS approval that only ``ams.approver`` may. An approval with no
    ``approver_role`` keeps the pre-R-8 behaviour; admin and an O-4 assigned
    approver (``via``) pass without the role.

    "No ``approver_role``" means no PLATFORM role (``auth.VALID_ROLES`` — the closed set
    a token can carry, realm == VALID_ROLES): the runtime default ``"approver"``
    (``workflow.py``, a step without one — e.g. the chat tool plan's write gate), an
    intake label (``"quản lý"``) or a builder-typed label is held by nobody, so enforcing
    it would turn every such approval admin-only. Also gates enabling auto-approve.
    """
    from .auth import VALID_ROLES

    required = str(appr.get("approver_role") or "").strip()
    if not required or required not in VALID_ROLES:
        return ""
    from ..runtime.workers.membership import is_admin

    if not strict and (via in _ROLE_GATE_EXEMPT_VIAS or is_admin(p)):
        return ""
    roles = {r.strip() for r in (getattr(p, "roles", None) or []) if isinstance(r, str)}
    return "" if required in roles else required


def _assert_approver_role(appr: dict, p: Principal, *, via: str, approval_id: str,
                          strict: bool = False) -> None:
    required = approver_role_required(appr, p, via=via, strict=strict)
    if not required:
        return
    from .errors import workflow_problem
    raise workflow_problem(
        "PERMISSION_DENIED",
        detail=f"Phiếu này chỉ người có vai trò '{required}' được quyết.",
        detail_en=f"Only a holder of the '{required}' role may decide this request.",
        resolution=f"Nhờ người có vai trò '{required}' xử lý phiếu này.",
        resolution_en=f"Ask a holder of the '{required}' role to decide it.",
        scope="approvals", phase="approval",
        resource_id=approval_id,
        extensions={"reason": "approver_role_required", "required_role": required})


def _decidable(store, approval_id: str, p: Principal) -> dict:
    """The approval, after every gate a decider must pass (tenant, O-4, R-8, TD-0465)."""
    appr = store.get_approval(approval_id)
    if not appr:
        raise HTTPException(404, "approval not found")
    # Hard tenant gate (same defect class as the /inbox + /approvals reads, but a
    # MUTATION — a tenant-B approver guessing a tenant-A approval_id could approve/
    # reject it and signal that run's workflow). Gate on the approval's OWNING run
    # (server-authoritative chain). Admin bypass; legacy chain-less run allowed;
    # 404 unknown run; 403 cross-tenant. Reuses the run-scoped gate.
    from .routes_runs_views import _assert_run_tenant
    from .routes_runs import _get_store as _runs_get_store
    via = ""
    from ._approval_cross_tenant import decides_elsewhere
    if appr.get("run_id"):  # always set by create_approval; legacy run-less rows
        # cross-tenant-person-pat R-10: a row assigned BY NAME to a person who works in
        # the run's tenant skips only this tenant check; the gates below still run.
        if not decides_elsewhere(store, appr, p, home=tenant_of(p)):
            _assert_run_tenant(_runs_get_store(), appr["run_id"], p)  # cannot be isolated
        # O-4 BEFORE the self-decision rule: "you are not the assigned approver" is
        # the coarser, identity-level answer; both are 403 and both are fail-closed.
        via = _assert_assigned_approver(_runs_get_store(), appr["run_id"], p, approval_id,
                                        appr.get("assigned_sub"))
    # R-8: the approval's role (unless admin / assigned approver), then SoD.
    _assert_approver_role(appr, p, via=via, approval_id=approval_id)
    if appr.get("run_id"):
        _assert_not_initiator(_runs_get_store(), appr["run_id"], p, approval_id, appr)
    refuse_if_run_ended(_runs_get_store(), appr, approval_id)  # #2111: 409, nothing written
    return appr


#: Said when a gate refuses without a sentence of its own (the tenant gate's plain 403).
_NOT_YOURS = "Anh chị không có quyền quyết định phiếu này."
_NO_DECIDE_PERMISSION = "Anh chị chưa có quyền duyệt phiếu."


def decide_refusal(store, approval_id: str, p: Principal) -> str | None:
    """Why ``p`` may not decide this approval (safe Vietnamese text), ``None`` when they
    may. The read-side twin of ``decide``'s gates BY CONSTRUCTION: it runs the route's
    permission and :func:`_decidable` themselves, so a card can never promise what the
    route refuses (spec chat-inline-approval R-2). Decides nothing, and runs on every read of a
    transcript, so it stays out of the evaluator's enforcement telemetry."""
    from .authz_evaluator import authorize
    from .errors import AppException

    if not authorize(p, "approvals.decide", _telemetry=False).allow:
        return _NO_DECIDE_PERMISSION
    try:
        appr = _decidable(store, approval_id, p)
        refuse_card_if_actor_not_ready(store, appr, approval_id)  # #2156: the card's «Đồng ý»
    except AppException as exc:
        return exc.safe_detail
    except HTTPException:
        return _NOT_YOURS
    return None


@router.get("/approvals/{approval_id}/options/{input_name}")
async def options(approval_id: str, input_name: str, q: str = "",
                  limit: int = Query(20, ge=1, le=100),
                  values: str = Query("", max_length=4000),
                  p: Principal = Depends(require_permission("approvals.decide")),
                  creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    """R-10: choices of one editable input, loaded AS THE APPROVER (``q`` = search;
    ``values`` = the card's unsaved edits as JSON, read only to fill a dependent list)."""
    from ._approval_options import choices
    store = _get_store()
    appr = _decidable(store, approval_id, p)
    return await choices(store, appr, input_name, query=q, limit=limit,
                         token=getattr(creds, "credentials", None), sub=str(p.username),
                         edits=values)


@router.post("/approvals/{approval_id}/decide")
async def decide(approval_id: str, body: ApprovalDecision,
    p: Principal = Depends(require_permission("approvals.decide")),
    creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    from .app import _deliver_approval_signal
    store = _get_store()
    appr = _decidable(store, approval_id, p)
    combined_comment = body.comment
    if body.reason_category or body.reason_note:
        prefix = f"[{body.reason_category}] " if body.reason_category else ""
        combined_comment = f"{prefix}{body.reason_note or body.comment or ''}".strip() or None

    # MR-F / P1-7 (no-wedge). The DB decision and the durable Temporal signal are
    # TWO writes that can split: a prior decide can have already transitioned the
    # row terminal (the DB is the single source of terminal truth) while the
    # follow-up ``approve`` signal failed TRANSIENTLY (a Temporal blip) — leaving
    # the run wedged AWAITING a signal it will never get. The OLD code hard-409'd
    # any non-pending row, so the operator could never RE-DELIVER the signal to
    # unblock the run. Now: if the row is ALREADY terminal, treat this decide as an
    # idempotent SIGNAL RE-DELIVERY — re-send the ``approve`` signal (the workflow
    # confirms terminal with the store before resuming, so a duplicate signal is a
    # safe no-op) and return success, instead of wedging the operator with a 409.
    already_terminal = appr.get("status") in ("approved", "rejected")
    if already_terminal:  # a re-delivery: ``amendments`` are ignored (R-10)
        return await _deliver_approval_signal(
            approval_id, appr, appr.get("status"), p.username, combined_comment,
            body.reason_category, body.reason_note)
    # ams-w1 R-20: an ``approved`` decision needs every entry-required editable input
    # filled (effective value + this decision's amendments) — refused (422) with
    # nothing recorded/decided. Runs BEFORE amendments are recorded.
    _assert_required_filled(store, appr, body)
    # #2156 / #2259: approving OR rejecting writes as the CURRENT Monitor; one with no usable
    # PAT ⇒ 409, the approval stays pending and nothing below is written.
    await refuse_if_actor_not_ready(
        store, appr, approval_id, status=body.status, amendments=body.amendments,
        token=getattr(creds, "credentials", None), sub=str(p.username))
    if body.amendments:  # R-10: validated + recorded BEFORE the decision is written
        await _take_amendments(store, appr, body, p, creds)

    result = store.decide_approval(approval_id, body.status, decided_by=p.username, comment=combined_comment)
    if result is None:
        raise HTTPException(404, "approval not found")
    from ..runtime import approval_step_policy as asp
    asp.audit_self_decided(store, appr, str(p.username), body.status)
    refuse_if_run_ended(store, result, approval_id)  # #2111: the run ended behind the gate
    # Quorum gate (governance-policy enforcement): decide_approval is the SINGLE
    # source of terminal truth. ``result["terminal"]`` is the SIGNAL-GATING flag —
    # True ONLY when THIS decision transitioned the row terminal (quorum reached or
    # first reject), so the run is signalled/resumed EXACTLY once. A partial approve
    # (k < N) OR a re-decide of an already-settled row returns terminal=False and
    # MUST NOT signal (no premature resume, no double-resume). The already-terminal
    # re-delivery above handles the wedge case; the store's no-op-on-settled is the
    # race-safe backstop (two concurrent terminal-causing requests).
    terminal = bool(result.get("terminal"))
    if not terminal:
        return {
            "approval_id": approval_id,
            "status": "pending",
            "approvals": result.get("approvals", 0),
            "required": result.get("required", 1),
            "escalated": bool(result.get("escalated")),
        }
    if result.get("status") == "approved" and appr.get("run_id"):
        _vault_approver_bearer(store, appr["run_id"], approval_id, creds, p.username)
    return await _deliver_approval_signal(
        approval_id, appr, result.get("status"), p.username, combined_comment,
        body.reason_category, body.reason_note, result=result)


def _assert_required_filled(store, appr: dict, body: ApprovalDecision) -> None:
    """Refuse an ``approved`` decision while an entry-required editable input is empty
    (R-20). The effective value = the run's inputs + earlier amendments, overlaid with
    THIS decision's ``amendments``. Only applies on approve of a run-backed approval;
    rejection and terminal re-delivery never reach here."""
    if body.status != "approved" or not appr.get("run_id"):
        return
    from ._approval_options import _context, refused
    from ..runtime.approval_amendments import effective_inputs, required_missing

    run, definition = _context(store, appr)
    overlay = {k: v.strip() for k, v in (body.amendments or {}).items()
               if isinstance(v, str)}
    values = {**effective_inputs(store, run), **overlay}
    missing = required_missing(definition, str(appr["step_id"]), values)
    if missing:
        raise refused(missing)


async def _take_amendments(store, appr: dict, body: ApprovalDecision, p: Principal,
                           creds) -> None:
    from ._approval_options import refused, take_amendments

    if body.status != "approved" or not appr.get("run_id"):
        raise refused({k: "Chỉ sửa được khi duyệt." for k in body.amendments or {}})
    await take_amendments(store, appr, body.amendments or {}, actor=str(p.username),
                          token=getattr(creds, "credentials", None), prefilled=body.prefilled or ())


def _vault_approver_bearer(store, run_id: str, approval_id: str, creds, actor: str) -> None:
    """Spec mcp-aegis-jira-confluence R-11: an ``approver_pat`` step of this run acts as
    its APPROVER, so the approver's bearer is kept (run-scoped, TTL, vault) BEFORE the run
    is signalled. Best-effort: the decision is already durable; a missing bearer makes
    that step stop with a readable reason (``mcp_person_pat``), never borrow another's."""
    from ..runtime.tools.mcp_person_pat import vault_approver_bearer
    from .routes_sessions import _get_vault

    try:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            vault_approver_bearer(conn, _get_vault(), run_id=run_id, approval_id=approval_id,
                                  token=getattr(creds, "credentials", None), actor=actor)
    except Exception as exc:  # noqa: BLE001 - see docstring: never undo a recorded decision
        logger.warning("approver bearer not vaulted (run=%s approval=%s): %s",
                       run_id, approval_id, type(exc).__name__)
