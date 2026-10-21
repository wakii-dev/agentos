"""Human soft-delete of ONE FAQ (spec R-32, T-13; AD-3).

Split out of :mod:`services.runtime.knowledge.faq_lifecycle` for the 500-LOC code
health budget (rules.md §6.2) — **NOT** a second lifecycle authority. ``faq_lifecycle``
re-exports :func:`delete_faq` and :class:`DeleteNotPermitted`, so
``faq_lifecycle.delete_faq`` stays the one import surface every caller (the route, the
tests) already expects. It lives beside ``faq_lifecycle`` rather than inside it because
the two express OPPOSITE reversibility rules and must not be read as one: the
feedback/document lifecycle RESTORES rows automatically, a human delete must never be
undone — so keeping them in separate files is the documentation.

Soft-delete, by B Q15 / AD-3:

* it is a STATUS flip to
  :data:`~services.runtime.migrations.kb_faq_delete_wave4.STATUS_DELETED`, never a hard
  ``DELETE`` and never a new column — the row, its ``kb_faq_revision`` history and its
  ``kb_gate_log`` trail all survive, which is the whole point ("giữ audit");
* ``deleted`` sits in NO restore query (``faq_lifecycle.restore_for_document`` selects
  ``retracted`` only), so a source-document archive→restore cycle cannot resurrect a row
  a person deliberately removed;
* permission is the EXISTING ``approval_chain.may_act`` (AD-3): whoever may give the
  FAQ's chain a verdict may delete it. No new permission key, no second grant path
  (OQ-1 wave-3 (b): RBAC is the only door to a verdict).
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from . import faq_gate as gate, faq_store

logger = logging.getLogger(__name__)


class DeleteNotPermitted(Exception):
    """The caller's roles may not delete this FAQ (AD-3). Carries ``message_vi`` so the
    route can answer 403 with a readable reason, like the chain's ``ChainRoleError``."""

    def __init__(self, message_vi: str) -> None:
        super().__init__(message_vi)
        self.message_vi = message_vi


def _gate_version() -> str:
    from services.api.config_flags_extra import kb_gate_version

    return kb_gate_version()


def _may_delete(conn: Any, tenant_id: str, row: dict[str, Any],
                roles: Sequence[str]) -> bool:
    """Whether ``roles`` may soft-delete ``row`` (AD-3).

    **No new permission, no second authority surface** (OQ-1 wave-3 (b): RBAC is the
    only path that opens a verdict). The right to delete is exactly the right to say
    "no" to the FAQ: whoever ``may_act`` on its governing approval chain. Resolved
    through the SAME ``approval_chain.may_act`` that gates ``reject`` and that the
    ``can_act`` flag on ``GET /kb/approval/chain`` renders from — so a button that
    offers delete can never beat an endpoint that then refuses it (the R-12 "click,
    then 422" class). A row inside the chain is judged against its pending stage; a row
    outside it (published/rejected/retracted) against any stage that could act on its
    chain. No chain configured ⇒ historical behaviour: a plain editor may delete, since
    there is no governance to defer to (degrade-to-resolvable, not fail-shut).
    """
    from . import faq_approval

    chain = faq_approval.resolve_chain(
        conn, tenant_id,
        category_id=faq_approval.category_of_row(row)).require()
    if not chain:
        return True  # no governance configured — the editor right already gated us
    pending = faq_approval.pending_stage(chain, row)
    if pending is not None:
        return faq_approval.may_act(pending, roles)
    # Out-of-chain row: whoever may act on ANY stage of its chain may remove it
    # (the same role set that could have rejected it before it left the chain).
    return any(faq_approval.may_act(stage, roles) for stage in chain)


def _acting_role_for(conn: Any, tenant_id: str, row: dict[str, Any],
                     roles: Sequence[str]) -> str:
    """The chain role this caller acted as, for the journal (R-19) — '' outside a chain.

    Mirrors ``faq_approval.acting_role`` for the stage that authorised the delete: the
    pending stage inside the chain, else the first stage the caller may act on.
    """
    from . import faq_approval

    chain = faq_approval.resolve_chain(
        conn, tenant_id,
        category_id=faq_approval.category_of_row(row)).require()
    if not chain:
        return ""
    stage = faq_approval.pending_stage(chain, row) or next(
        (s for s in chain if faq_approval.may_act(s, roles)), None)
    return faq_approval.acting_role(stage, roles) if stage else ""


def delete_faq(conn: Any, tenant_id: str, faq_id: int, *, actor: str,
               roles: Sequence[str], reason: str = "") -> dict[str, Any] | None:
    """Soft-delete ONE FAQ (R-32). Keeps the row + revision history + journal; never a
    hard ``DELETE`` and never a new column. Caller commits.

    * **permission** — ``roles`` must satisfy :func:`_may_delete` (AD-3), else
      :class:`DeleteNotPermitted`;
    * **gate** — :func:`faq_gate.verify_deletable` refuses a second delete of an
      already-``deleted`` row (returns the row unchanged, no new journal line);
    * **effect** — snapshot into ``kb_faq_revision``, flip ``status`` to
      :data:`~services.runtime.migrations.kb_faq_delete_wave4.STATUS_DELETED`, and DROP
      the embedding (as ``reject`` does) so it cannot serve even if the status were
      flipped by hand;
    * **audit** — one ``kb_gate_log`` row with the new ``deleted`` decision, the actor
      and the actor's ROLE (R-19: who, which role, when) — this IS the soft-delete:
      the removal is reversible on paper only, the trail is permanent;
    * **reversibility** — the ``deleted`` status is in NO ``faq_lifecycle`` restore
      query, so a source-document archive→restore cycle cannot resurrect it (see
      ``faq_lifecycle.restore_for_document``).

    Returns the updated row, or ``None`` if the FAQ does not exist in this tenant (a
    stale FE id is not an exception).
    """
    from services.runtime.migrations.kb_faq_delete_wave4 import (
        DECISION_DELETED, STATUS_DELETED,
    )

    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    if not _may_delete(conn, tenant_id, row, roles):
        raise DeleteNotPermitted(
            "Bạn không có quyền xoá FAQ này — chỉ vai được quyết định (duyệt/từ chối) "
            "trên FAQ này mới được xoá.")
    verdict = gate.verify_deletable(str(row.get("status") or ""))
    if not verdict.ok:
        logger.info("kb faq %s already deleted — soft-delete is a no-op", faq_id)
        return row
    detail = " ".join(str(reason or "").split())[:500] or "xoá FAQ (soft-delete)"
    faq_store.add_revision(conn, tenant_id, int(faq_id),
                           note=f"soft-delete: {detail}", edited_by=actor)
    if not faq_store.update_faq(conn, tenant_id, int(faq_id), status=STATUS_DELETED,
                                embedding=None, bump_revision=True):
        return row
    actor_role = _acting_role_for(conn, tenant_id, row, roles)
    faq_store.log_gate(
        conn, tenant_id, subject_kind=gate.SUBJECT_FAQ, decision=DECISION_DELETED,
        subject_id=int(faq_id), document_id=row.get("source_document_id"),
        section_path=str(row.get("section_path") or ""),
        reason_code=gate.REASON_MANUAL, detail=detail,
        gate_version=_gate_version(), actor=actor, actor_role=actor_role)
    logger.info("kb faq %s soft-deleted by %s (role=%s)", faq_id, actor, actor_role)
    return faq_store.get_faq(conn, tenant_id, faq_id)


__all__ = ["DeleteNotPermitted", "delete_faq"]
