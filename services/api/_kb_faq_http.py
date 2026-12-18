"""The FAQ admin router's HTTP envelope: the ``kb.faq.edit`` gate + error bodies.

Split out of :mod:`services.api.routes_kb_faq` so that file stays inside its
400-LOC route budget (rules.md §6.2) once R-6 (review transitions) and R-11
(paraphrase suggestions) landed on it. Pure HTTP shaping — no DB, no business
rule: the lifecycle lives in :mod:`services.api._kb_faq_db`.

**One error envelope for the whole FAQ surface (R-6).** Every failure is a JSON
object with a machine ``error`` code AND a ``message_vi`` the screen shows as-is:

================================  =====  =======================================
``FORBIDDEN_FAQ_EDIT``            403    caller lacks ``kb.faq.edit``
``VALIDATION_ERROR``              422    refused save (ungrounded number/date, …)
``FAQ_NOT_FOUND``                 404    no such FAQ in the caller's tenant
``INVALID_TRANSITION``            409    row state forbids this review step
``STAGE_AMBIGUOUS``               409    chain is per-category, this FAQ has none
``FORBIDDEN_SOD``                 403    right role, but this person acted before
``FORBIDDEN_DEPARTMENT``          403    no level in the FAQ's department (R-4)
``ADMIN_READ_ONLY``               403    platform admin: read + configure only (D-15)
``FINAL_STAGE_ONLY``              403    owner-lock / serving document (D-4)
``OVERRIDE_FORBIDDEN``            403    only the final stage overrides the gate
``STALE_VERSION``                 409    row changed since read (BR-19, D-12)
``FAQ_TERMINAL``                  409    Huỷ / Đã gỡ — no way out (R-2)
``SEND_BACK_DISABLED``            409    no send-back in the chain (D-4)
``GATE_BLOCKED``                  422    grounding gate refused (R-10, R-10b)
================================  =====  =======================================

The last two are R-13. ``STAGE_AMBIGUOUS`` is a 409 like every other chain-state
refusal (the request was fine, the CONFIGURATION cannot answer it) and
``FORBIDDEN_SOD`` a 403 beside the other "this step is not yours" codes — same
shapes, so the screen keys off ``error`` and never re-reads Vietnamese prose.

Before this, a missing permission answered with the generic gate's bare string
(``"requires one of roles for 'kb.faq.edit': [...]"``) — an English sentence a
Vietnamese screen could only print verbatim or pattern-match, and the FE cannot
distinguish "no permission" from "validation failed" by code.
"""
from __future__ import annotations

from typing import Any, Callable

from fastapi import Depends, HTTPException

from .auth import Principal, current_principal, require_permission

READ = "kb.admin"
EDIT = "kb.faq.edit"

#: Constructed at import ONLY for its fail-on-boot key validation
#: (``require_permission`` raises for a key outside the ``PERMISSIONS`` registry,
#: so a typo kills the boot instead of 403-ing in prod). The request-time decision
#: for EDIT routes runs through :func:`require_faq_edit`.
_EDIT_KEY_CHECKED = require_permission(EDIT)


def require_faq_edit(p: Principal = Depends(current_principal)) -> Principal:
    """``kb.faq.edit`` gate whose denial is a READABLE envelope (R-6).

    The decision comes from ``authz_evaluator.authorize`` — the SAME single
    evaluator ``require_permission`` uses (matrix: DB override → code default,
    fail-safe DENY) — so what is owned here is the error SHAPE, never a second
    authz rule.
    """
    from .authz_evaluator import authorize

    if not authorize(p, EDIT).allow:
        raise HTTPException(403, {
            "error": "FORBIDDEN_FAQ_EDIT",
            "required_permission": EDIT,
            "message_vi": "Bạn không có quyền sửa FAQ. Hãy liên hệ quản trị kho "
                          "văn bản để được cấp quyền.",
        })
    return p


def unwrap_validation(exc: ValueError) -> HTTPException:
    """422 for a refused save. The store's messages are already Vietnamese, so they
    ARE the ``message_vi``; ``detail`` is kept for the existing FE read path."""
    return HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc),
                               "message_vi": str(exc)})


def not_found() -> HTTPException:
    return HTTPException(404, {"error": "FAQ_NOT_FOUND",
                               "message_vi": "Không tìm thấy FAQ này."})


def invalid_transition(exc: Exception, *, status: str) -> HTTPException:
    """409, not 422: the REQUEST was fine, the ROW is in a state this step forbids."""
    return HTTPException(409, {"error": "INVALID_TRANSITION", "status": status,
                               "detail": str(exc), "message_vi": str(exc)})


def invalid_status(allowed: tuple[str, ...], *, field: str = "status") -> HTTPException:
    """422 for a ``?status=`` / ``?review_state=`` the vocabulary does not contain.

    Rejected rather than ignored: an empty list for a typo'd filter is readable,
    an UNFILTERED list answered to a filtered question is a lie.
    """
    return HTTPException(422, {
        "error": "VALIDATION_ERROR",
        "fields": {field: f"chỉ nhận {sorted(allowed)}"},
        "message_vi": "Trạng thái FAQ không hợp lệ.",
    })


def chain_conflict(exc: Any) -> HTTPException:
    """409 for an approval-chain state refusal (``faq_approval.ChainStateError``).

    The engine's machine ``code`` is surfaced as ``error`` (``NOT_IN_CHAIN`` /
    ``WRONG_GRANULARITY`` / ``NO_CHAIN`` / ``NOTHING_PENDING`` / ``STAGE_NOT_FOUND`` /
    ``ALREADY_PUBLISHED`` /
    ``STAGE_AMBIGUOUS`` / ``INVALID_TRANSITION``) so the screen can react per case
    instead of matching Vietnamese prose; the message itself is already Vietnamese and
    IS the ``message_vi``.
    """
    return HTTPException(409, {"error": getattr(exc, "code", "INVALID_TRANSITION"),
                               "status": getattr(exc, "status", ""),
                               "detail": str(exc), "message_vi": str(exc)})


def chain_forbidden(exc: Any) -> HTTPException:
    """403 for "this step is not yours" (``faq_approval.ChainRoleError``).

    Separate from :func:`require_faq_edit`'s 403: the caller DOES hold ``kb.faq.edit``,
    the refusal comes from the stage's ``role`` / ``can_edit`` — or, under R-13, from
    the stage's ``sod_mode`` (``FORBIDDEN_SOD``: the right role, the wrong PERSON,
    because this one already moved the FAQ through the previous step). All of those are
    DATA, so the body names the stage and the required role rather than a permission key.
    """
    stage = getattr(exc, "stage", None)
    return HTTPException(403, {
        "error": getattr(exc, "code", "FORBIDDEN_APPROVAL_STAGE"),
        "stage_key": getattr(stage, "stage_key", ""),
        "required_role": getattr(stage, "role", ""),
        "department": getattr(exc, "department", ""),
        "detail": str(exc), "message_vi": str(exc),
    })


def stale_version(exc: Any) -> HTTPException:
    """409 ``STALE_VERSION`` (BR-19 / D-12): someone wrote the row since the caller read
    it. Names who and when, so the screen says "Đã được [người] xử lý lúc [thời điểm]"."""
    who = str(getattr(exc, "edited_by", "") or "người khác")
    when = getattr(exc, "updated_at", None)
    stamp = when.isoformat() if hasattr(when, "isoformat") else (str(when) if when else "")
    return HTTPException(409, {
        "error": "STALE_VERSION", "code": "STALE_VERSION", "edited_by": who,
        "updated_at": stamp, "current_row_version": getattr(exc, "current", None),
        "message_vi": f"Đã được {who} xử lý lúc {stamp or 'vừa rồi'} — hãy tải lại rồi "
                      "thao tác tiếp."})


def gate_blocked(exc: Any) -> HTTPException:
    """422 ``GATE_BLOCKED`` (R-10 / R-10b): the grounding gate refused content going
    straight to Đã duyệt; ``mismatch`` is WHERE it differs from the source. The final
    stage may resend with ``override_gate`` + ``override_reason``."""
    outcome = getattr(exc, "outcome", None)
    return HTTPException(422, {
        "error": "GATE_BLOCKED", "code": "GATE_BLOCKED",
        "reason": getattr(outcome, "reason", ""), "mismatch": str(exc),
        "detail": str(exc), "message_vi": str(exc)})


def faq_errors(call: Callable[[], Any]) -> Any:
    """Run one FAQ write and map its failures to the ONE envelope of this surface:
    stale version 409 · not yours / department / admin read-only 403 · gate 422 ·
    chain state 409 · row state 409 · validation 422. After a committed write, the BR-15
    events it enqueued are delivered at once (``kb_notify.flush_emitted``, R-16)."""
    from services.runtime.knowledge import faq_approval, kb_notify
    from services.runtime.knowledge.faq_lifecycle_store import StaleVersion

    try:
        result = call()
        kb_notify.flush_emitted()
        return result
    except StaleVersion as exc:
        raise stale_version(exc)
    except PermissionError as exc:   # ChainRoleError · department_access.DepartmentDenied
        raise chain_forbidden(exc)
    except faq_approval.GateBlocked as exc:
        raise gate_blocked(exc)
    except faq_approval.ChainStateError as exc:
        raise chain_conflict(exc)
    except ValueError as exc:
        if hasattr(exc, "status"):  # _kb_faq_db.TransitionError
            raise invalid_transition(exc, status=str(getattr(exc, "status", "")))
        raise unwrap_validation(exc)


def require_row_version(value: Any, field: str = "row_version") -> Any:
    """D-12 / R-17: every FAQ write carries the version the screen showed. Missing ⇒
    422 in the shared envelope (not pydantic's untranslated field report), so a client
    that forgot it is told what to send instead of silently overwriting a colleague."""
    if value is None or (isinstance(value, dict) and not value):
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR", "fields": {field: "bắt buộc"},
            "message_vi": "Thiếu số phiên bản bản ghi đang xem (row_version) — hãy tải "
                          "lại FAQ rồi thao tác, để không ghi đè thay đổi của người khác."})
    return value


def override_reason(override_gate: bool, reason: str) -> str:
    """R-10b: ``override_gate`` without a reason is 422; without the flag the reason is
    ignored (an override is a deliberate act, never a side effect of a filled field)."""
    if not override_gate:
        return ""
    text = " ".join(str(reason or "").split())
    if not text:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR", "fields": {"override_reason": "bắt buộc"},
            "message_vi": "Vượt cổng bám văn bản bắt buộc nhập lý do (tối đa 500 ký tự)."})
    return text


def stage_unactionable_422(warnings: list[dict[str, Any]], *,
                           payload: dict[str, Any] | None = None) -> HTTPException:
    """422 for a chain write that LANDED but left a step nobody can decide (R-12/R-13).

    **The write is APPLIED and the answer is still 422.** Hard-blocking would deadlock
    the admin: repairing a wrong configuration can require the two halves to be saved
    in either order, and if the broken half is the STAGE there is no other door. So the
    row is saved, the response carries ``applied: true``, and ``detail`` OPENS with "Đã
    LƯU" — a client that only renders the error string still tells the truth.

    Identical envelope to ``PUT /admin/rbac-permissions`` (T-7): one shape for both
    halves of the same invariant, so the FE has one banner, not two. ``VALIDATION_ERROR``
    is reused deliberately — ``warnings[].code`` already carries the machine-readable
    cause (``APPROVAL_STAGE_UNACTIONABLE``), and a second top-level code would make the
    FE match on two things to learn one fact.
    """
    first = warnings[0] if warnings else {}
    return HTTPException(422, {
        "error": "VALIDATION_ERROR",
        "applied": True,
        "detail": ("Đã LƯU thay đổi bước duyệt, nhưng chuỗi phê duyệt KB hiện có bước "
                   "không ai quyết được: " + str(first.get("message_vi") or "")),
        "message_vi": ("Đã LƯU thay đổi bước duyệt, nhưng chuỗi phê duyệt KB hiện có "
                       "bước không ai quyết được: "
                       + str(first.get("message_vi") or "")),
        "warnings": warnings,
        **({"stage": payload} if payload is not None else {}),
    })


def chain_warnings(conn: Any, tenant_id: str) -> list[dict[str, Any]]:
    """D-A2's warnings for one tenant — ``[]`` when the invariant holds.

    The producer is ``knowledge.approval_consistency`` (T-7), the ONE definition of
    "this step's role cannot pass the ``kb.faq.edit`` gate". Read through here so the
    admin banner, the queue's third state ("nobody can decide at this step" ≠ "nothing
    to do"), the Prometheus gauge and the boot check are all the same number.
    """
    from services.runtime.knowledge import approval_consistency as consistency

    return consistency.warnings(conn, tenant_id)


def _audit_stage_write(tenant_id: str, actor: str, row: dict[str, Any]) -> None:
    """Admin audit for a chain write (``audit_events``, the v3 admin-write trail, as
    ``routes_rbac`` does for the matrix). Runs AFTER the commit, before the R-12 check."""
    from .app import get_store

    get_store().audit(
        event_type="kb.approval_stage.write", actor=actor, tenant_id=tenant_id,
        payload={k: row.get(k) for k in ("id", "stage_key", "role", "ord", "status",
                                         "granularity", "sod_mode", "category_id")},
    )


def stage_written(conn: Any, tenant_id: str, actor: str,
                  row: dict[str, Any]) -> dict[str, Any]:
    """Run D-A2 right after a chain write — the THIRD call site of the R-12 invariant.

    The other two are boot and the RBAC matrix write (both T-7); this is the half that
    edits the CHAIN. Without it an admin could create a step naming a role nobody holds
    and get a cheerful 200, freezing every FAQ that reaches it with no error anywhere.

    Returns the row when the chain is sound; otherwise the response is 422
    (:func:`stage_unactionable_422`) and the write STAYS.

    **The write is COMMITTED here, before the check can raise.** ``kb_connection``
    rolls back on exception, so checking inside the open transaction would undo the
    very row the 422 says was applied — ``applied: true`` would be a lie and the admin
    could never repair the configuration from this side. (The RBAC call site is
    "applied" for the same reason: ``rbac_store.set_roles`` commits in its own
    transaction before the check runs.)

    A failure OF THE CHECK ITSELF is logged and swallowed: the write succeeded, so
    answering 500 would tell the admin the opposite of the truth.
    """
    import logging

    conn.commit()
    _audit_stage_write(tenant_id, actor, row)
    try:
        found = chain_warnings(conn, tenant_id)
    except Exception as exc:  # noqa: BLE001 — the write succeeded; never 500 over a check
        logging.getLogger("agentos.api.kb_approval").warning(
            "kb approval consistency check after a stage write skipped (%s): %s",
            type(exc).__name__, exc)
        return row
    if not found:
        return row
    logging.getLogger("agentos.api.kb_approval").warning(
        "kb approval stage write left %d unactionable stage(s) tenant=%s actor=%s",
        len(found), tenant_id, actor)
    raise stage_unactionable_422(found, payload=row)


def not_found_stage(stage_id: Any) -> HTTPException:
    return HTTPException(404, {
        "error": "STAGE_NOT_FOUND",
        "message_vi": f"Không tìm thấy bước duyệt #{stage_id} trong đơn vị này.",
    })


def shared_stage_409(existing: dict[str, Any]) -> HTTPException:
    """409 for patching a SHARED step: read-only, with the remedy named.

    One unit's admin must not re-point a step another unit's FAQ are waiting at, so the
    way to change it for yourself is to ``POST`` the same ``stage_key`` — a tenant
    override. Same contract (and same wording shape) as ``CATEGORY_IS_SHARED``.
    """
    detail = (f"Bước “{existing.get('label')}” là bước dùng chung — không sửa trực "
              "tiếp. Hãy tạo bước riêng của đơn vị bằng POST /kb/approval/stages với "
              f"cùng mã ({existing.get('stage_key')}).")
    return HTTPException(409, {"error": "STAGE_IS_SHARED",
                               "status": str(existing.get("status") or ""),
                               "detail": detail, "message_vi": detail})


__all__ = [
    "EDIT", "READ", "chain_conflict", "chain_forbidden", "chain_warnings", "faq_errors",
    "gate_blocked", "invalid_status", "override_reason", "stale_version", "invalid_transition", "not_found", "not_found_stage",
    "require_faq_edit", "require_row_version", "shared_stage_409", "stage_unactionable_422",
    "stage_written",
    "unwrap_validation",
]
