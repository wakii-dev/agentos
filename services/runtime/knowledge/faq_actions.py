"""FAQ review states + the per-caller button authority (R-6, R-25, R-12; spec
kb-doc-faq-lifecycle R-3, R-4, R-7, R-8, R-10b, D-4, D-15).

Split out of :mod:`services.runtime.knowledge.faq_store` for the 500-LOC budget
(rules.md §6.2) — **NOT** a second authority surface. ``faq_store`` re-exports every
name here, so ``faq_store.STATUS_*`` / ``faq_store.REQUEST_CHANGES_FROM`` /
``faq_store.FAQ_ACTIONS`` / ``faq_store.allowed_actions`` stay the one import surface.

:func:`allowed_actions` answers "which buttons does THIS caller get on THIS row" by
asking exactly the questions the write endpoints ask (Governance, never re-derived by
the client): the pending stage + skip-ahead (``approval_chain.acted_through``), the
owner-lock / "văn bản đang tra cứu" rule (``department_access.final_stage_only``), the
terminal rule (Huỷ / Đã gỡ), the department level (token claims, ADR-0097) + admin read-only rule
(``department_access.scope_roles``), the step's ``can_edit`` / granularity and its
separation of duties. :func:`actions_for_rows` is the DB-side half that gathers those
facts for a list page in one pass. A test drives every offered action through its
endpoint and every withheld one into a refusal (``test_kb_faq_actions_matrix``).
"""
from __future__ import annotations

from typing import Any, Callable, Sequence

from services.runtime.migrations._kb_vocab import CANCEL_BY_CODES, CANCEL_LEVEL_CODES

#: R-6 review states. ``changes_requested`` = "Yêu cầu chỉnh sửa" (historical, only
#: without a chain — D-4 removes send-back from every chain).
STATUS_CANDIDATE = "candidate"
STATUS_PUBLISHED = "published"
STATUS_CHANGES_REQUESTED = "changes_requested"

#: Statuses a reviewer may send back for changes (no-chain tenants only).
REQUEST_CHANGES_FROM: tuple[str, ...] = (
    STATUS_CANDIDATE, STATUS_PUBLISHED, "rejected", STATUS_CHANGES_REQUESTED,
)

#: Every row action the admin FAQ table can offer, each = one endpoint:
#: ``edit`` PATCH /kb/faq/{id} · ``approve`` POST /kb/approval/faq/{id}/approve ·
#: ``cancel`` POST /kb/faq/{id}/cancel (Huỷ, R-7) · ``remove`` POST /kb/faq/{id}/remove
#: (Gỡ, R-8) · ``override_gate`` = the caller may resend ``approve`` / ``edit`` with
#: ``override_gate`` + reason when the grounding gate refuses (D-14, final stage only) ·
#: ``retract`` / ``request_changes`` / ``restore`` / ``acknowledge`` the historical
#: doors — ONLY where no chain is configured (spec v2 R-34 / D-20: a lifecycle FAQ
#: never offers them; their routes answer 409).
FAQ_ACTIONS: tuple[str, ...] = (
    "edit", "approve", "cancel", "remove", "override_gate", "retract", "restore",
    "acknowledge", "request_changes",
)

#: ``duties(pending, target) -> bool``: separation of duties holds for the steps one
#: approve would cover (four-eyes + SoD — :func:`actions_for_rows` supplies it).
Duties = Callable[[Any, Any], bool]

_CONTEXT_SQL = (
    "SELECT f.id, f.row_version, f.origin_kind, f.source_kind, f.cancel_reason_code, "
    "       f.removal_code, d.serving AS document_serving, "
    "       c.owner_department_slug AS department_slug, "
    # spec kb-doc-faq-lifecycle R-2/R-7/R-8/R-21/D-14: what the row SAYS about its own
    # history, so the screen renders server facts instead of re-deriving them.
    "       f.display_seq, d.display_code AS document_display_code, f.gate_override, "
    "       f.cancel_by_level, f.cancel_stage, f.cancel_note, f.cancel_revision, "
    "       f.cancel_edited_before, f.removal_note "
    "FROM kb_faq f LEFT JOIN kb_document d ON d.id = f.source_document_id "
    "LEFT JOIN kb_category c ON c.id = d.category_id "
    "WHERE f.tenant_id = %s AND f.id = ANY(%s::bigint[])")


def _historical(row: dict[str, Any], status: str) -> list[str]:
    """No chain configured: the pre-lifecycle doors (ADR-0055 §6b)."""
    actions = ["edit"]
    if status == STATUS_PUBLISHED:
        actions.append("retract")
    if status in REQUEST_CHANGES_FROM:
        actions.append("request_changes")
    if status in ("retracted", "rejected", STATUS_CHANGES_REQUESTED):
        actions.append("restore")
    if bool(row.get("needs_review")):
        actions.append("acknowledge")
    return actions


def allowed_actions(row: dict[str, Any], chain: Sequence[Any], roles: Sequence[str] | None,
                    *, is_editor: bool, duties: Duties | None = None) -> list[str]:
    """The row actions the caller may take on this FAQ — exactly what the endpoints
    accept (R-25 / R-12).

    ``roles`` are the caller's roles ALREADY SCOPED to the row's department
    (``department_access.scope_roles``); ``None`` = the department refused them
    (``FORBIDDEN_DEPARTMENT`` / ``ADMIN_READ_ONLY``) ⇒ no action. ``chain`` is the
    STRICT chain of the row's category (``resolve_chain(...).require()``). Pure — the
    lifecycle facts (``cancel_reason_code``, ``removal_code``, ``origin_kind``,
    ``document_serving``) must be on ``row`` (:func:`actions_for_rows` adds them).
    """
    from . import department_access as access
    from .approval_chain import GRANULARITY_PER_QUESTION, acted_through, holds_final, may_act
    from .faq_approval import pending_stage
    from .faq_gate_proposal import is_proposed_cancel

    if not is_editor or roles is None or access.is_terminal(row):
        return []
    status = str(row.get("status") or "")
    if not chain:
        return _historical(row, status)
    pending = pending_stage(chain, row)
    actions: list[str] = []
    if pending is not None:
        target = acted_through(chain, pending, roles, final_only=access.final_stage_only(row))
        if target is None:
            return []
        if pending.can_edit:
            actions.append("edit")
        # #2769: a proposed cancel is decided one by one, whatever the step's granularity
        if (pending.granularity == GRANULARITY_PER_QUESTION or is_proposed_cancel(row)) and (
                duties is None or duties(pending, target)):
            actions.append("approve")
        # the D-14 override is the final stage's, on its edit as on its approve (#2749)
        if holds_final(chain, roles) and ("edit" in actions or "approve" in actions):
            actions.append("override_gate")
        actions.append("cancel")
        return actions
    if not may_act(chain[-1], roles):
        return []
    if status == STATUS_PUBLISHED:
        actions += ["edit", "override_gate", "remove"]
    return actions


def cancel_codes(row: dict[str, Any]) -> dict[str, str | None]:
    """``huy_boi`` on the wire (v2 R-36 / D-22, ONE mapping — ``_kb_vocab``): who
    cancelled (``cancel_by`` = AUTHOR | LEAD) and the FAQ's level when cancelled
    (``cancel_level`` = CAP_1 | CAP_2); ``None`` when not cancelled. The DB keeps 1 / 2."""
    return {"cancel_by": CANCEL_BY_CODES.get(row.get("cancel_by_level")),  # type: ignore
            "cancel_level": CANCEL_LEVEL_CODES.get(row.get("cancel_stage"))}  # type: ignore


def actions_for_rows(conn: Any, tenant_id: str, rows: list[dict[str, Any]], *, actor: str,
                     roles: Sequence[str], is_editor: bool) -> list[dict[str, Any]]:
    """Stamp each list row with its lifecycle facts (``row_version`` … — the version the
    screen must send back, D-12), ``review_state`` + ``display_code`` (R-2 / R-21,
    :mod:`faq_review_state`) and ``allowed_actions``. One context query for the page;
    chains and department scopes are resolved once per category / department."""
    from . import department_access as access
    from .faq_gate_proposal import proposal_of
    from .faq_review_state import faq_display_code, review_state
    from .approval_chain import (
        ChainRoleError, ChainStateError, assert_four_eyes, assert_sod, category_of_row,
        passed_stages, resolve_chain,
    )

    ids = [int(r["id"]) for r in rows]
    if ids:
        with conn.cursor() as cur:
            cur.execute(_CONTEXT_SQL, (tenant_id, ids))
            facts = {int(r["id"]): dict(r) for r in cur.fetchall()}
        for row in rows:
            row.update({k: v for k, v in facts.get(int(row["id"]), {}).items() if k != "id"})
    chains: dict[Any, tuple | None] = {}
    scopes: dict[Any, tuple[str, ...] | None] = {}
    for row in rows:
        cat = category_of_row(row)
        if cat not in chains:
            try:
                chains[cat] = resolve_chain(conn, tenant_id, category_id=cat).require()
            except ChainStateError:
                chains[cat] = None   # ambiguous step: every verdict refuses (409)
        dept = row.get("department_slug") or None
        if dept not in scopes:
            try:
                scopes[dept] = access.scope_roles(conn, tenant_id, actor=actor, roles=roles,
                                                  department=dept)
            except access.DepartmentDenied:
                scopes[dept] = None
        chain = chains[cat]
        row.update(cancel_codes(row))
        row["cancel_proposal"] = proposal_of(row)   # #2769 "Đề xuất huỷ · <lý do>"
        row["review_state"] = review_state(row, chain)
        row["display_code"] = faq_display_code(row.get("document_display_code"),
                                               row.get("display_seq"))

        def duties(pending: Any, target: Any, _row: dict = row, _chain: Any = chain) -> bool:
            try:
                for step in passed_stages(_chain, pending, target):
                    assert_four_eyes(_row, stage=step, actor=actor)
                    assert_sod(conn, tenant_id, faq_id=int(_row["id"]), chain=_chain,
                               stage=step, actor=actor)
            except ChainRoleError:
                return False
            return True

        row["allowed_actions"] = [] if chain is None else allowed_actions(
            row, chain, scopes[dept], is_editor=is_editor, duties=duties)
    return rows


__all__ = [
    "FAQ_ACTIONS", "REQUEST_CHANGES_FROM",
    "STATUS_CANDIDATE", "STATUS_CHANGES_REQUESTED", "STATUS_PUBLISHED",
    "actions_for_rows", "allowed_actions", "cancel_codes",
]
