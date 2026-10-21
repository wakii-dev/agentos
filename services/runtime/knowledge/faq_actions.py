"""FAQ review states + the per-caller button authority (R-6, R-25, R-12).

Split out of :mod:`services.runtime.knowledge.faq_store` for the 500-LOC budget
(rules.md §6.2) — **NOT** a second authority surface. ``faq_store`` re-exports every
name here, so ``faq_store.STATUS_*`` / ``faq_store.REQUEST_CHANGES_FROM`` /
``faq_store.FAQ_ACTIONS`` / ``faq_store.allowed_actions`` stay the one import surface
for every caller (``faq_approval``, ``routes_kb_faq``, the tests). The review-status
constants live here because :func:`allowed_actions` is their primary consumer and the
two must move together.
"""
from __future__ import annotations

from typing import Any, Sequence

#: R-6 review states. ``changes_requested`` = "Yêu cầu chỉnh sửa": the reviewer sends
#: the FAQ back with ``review_note`` instead of rejecting it. A row in this state is
#: OUT of T1 by construction — ``kb_answer_router._FAQ_SQL`` serves ``status =
#: 'published'`` only, so nothing extra has to pull it.
STATUS_CANDIDATE = "candidate"
STATUS_PUBLISHED = "published"
STATUS_CHANGES_REQUESTED = "changes_requested"

#: Statuses a reviewer may send back for changes. ``retracted`` / ``archived`` are
#: excluded on purpose: those rows are already out of service and the way back in is
#: ``restore`` (which re-runs the gate) — asking for an edit on them would promise a
#: review round-trip the lifecycle does not have.
REQUEST_CHANGES_FROM: tuple[str, ...] = (
    STATUS_CANDIDATE, STATUS_PUBLISHED, "rejected", STATUS_CHANGES_REQUESTED,
)

#: Every row action the admin FAQ table can offer. The server decides which of these a
#: given (row, caller) may do — the FE renders the set and never re-derives it from
#: ``status`` (R-25 / R-12: a button's authority lives in Governance, not in the client).
FAQ_ACTIONS: tuple[str, ...] = (
    "edit", "approve", "request_changes", "retract", "restore", "acknowledge",
)


def allowed_actions(row: dict[str, Any], chain: Sequence[Any], roles: Sequence[str],
                    *, is_editor: bool) -> list[str]:
    """The row actions THIS caller may take on THIS FAQ (R-25).

    The single source of truth for the FAQ table's buttons. It is computed from exactly
    the facts the real transitions check, so a button can never offer a move the
    endpoint then refuses (the old FE "click, then get a 422" bug, R-12 §44*):

    * reads (``kb.admin``) see the row but get an EMPTY set — every action here mutates,
      so ``is_editor`` (``kb.faq.edit``) gates the whole list;
    * while the row waits in the approval chain, both *edit* and the *approve* / *request
      changes* verdicts are governed by the PENDING STAGE's data — its ``role``
      (``may_act``) and its ``can_edit`` flag (``may_edit``) — so a review-only stage, or
      a stage belonging to another role, yields no button for that person;
    * outside the chain the lifecycle rules hold: ``published`` may be retracted or sent
      back for changes; ``retracted`` / ``rejected`` may be restored; a row flagged
      ``needs_review`` may be acknowledged.

    Pure: no DB, no mutation. ``chain`` is the already-resolved stage list
    (``approval_chain.load_chain``); an empty chain means "no governance configured", in
    which case edit falls back to the plain editor right.
    """
    from .approval_chain import may_act, may_edit
    from . import faq_approval

    if not is_editor:
        return []
    status = str(row.get("status") or "")
    pending = faq_approval.pending_stage(chain, row) if chain else None
    actions: list[str] = []

    # Edit: inside the chain only the pending stage's can_edit holders; otherwise any
    # editor (status_after_edit decides where the save lands).
    if pending is None or may_edit(pending, roles):
        actions.append("edit")

    if pending is not None:
        # In-chain verdicts belong to whoever may ACT on the pending stage.
        if may_act(pending, roles):
            actions.append("approve")
            if status in REQUEST_CHANGES_FROM:
                actions.append("request_changes")
    else:
        if status == STATUS_PUBLISHED:
            actions.append("retract")
            if status in REQUEST_CHANGES_FROM:
                actions.append("request_changes")
        if status in ("retracted", "rejected"):
            actions.append("restore")

    if bool(row.get("needs_review")):
        actions.append("acknowledge")
    return actions


__all__ = [
    "FAQ_ACTIONS", "REQUEST_CHANGES_FROM",
    "STATUS_CANDIDATE", "STATUS_CHANGES_REQUESTED", "STATUS_PUBLISHED",
    "allowed_actions",
]
