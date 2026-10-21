"""``GET /kb/faq`` list assembly — the chain resolution + per-row ``allowed_actions``
stamping + response envelope.

Split out of :mod:`services.api.routes_kb_faq` for the 400-LOC route budget
(rules.md §6.2) — **NOT** a second read path. The route in ``routes_kb_faq`` keeps its
decorator, permission dependency and docstring; it delegates only the body to
:func:`list_faq_response` here, so there is still exactly one ``GET /kb/faq``.
"""
from __future__ import annotations

from ._kb_faq_http import EDIT

__all__ = ["list_faq_response"]


def list_faq_response(
    p, *, status: str | None, origin: str | None, needs_review: bool | None,
    document_id: int | None, category_id: int | None, q: str | None,
    needs_dup_review: bool | None, limit: int,
) -> dict:
    """Build the ``GET /kb/faq`` response: the filtered rows, each stamped with the
    server's ``allowed_actions`` verdict (R-25 / R-12), plus the status + action
    vocabularies the FE echoes without spelling.

    An unknown ``status`` filter is rejected rather than silently returning everything:
    an empty list for a typo'd filter is readable, a full list is a lie.
    """
    from services.runtime.knowledge import faq_approval, faq_lifecycle, faq_store

    from . import _kb_db as kbdb
    from ._kb_faq_http import invalid_status
    from .auth import tenant_of
    from .authz_evaluator import authorize

    if status and status not in faq_store.FAQ_STATUSES:
        raise invalid_status(faq_store.FAQ_STATUSES)
    threshold, window = faq_lifecycle.thresholds()
    tenant_id = tenant_of(p)
    # R-25/R-12: the button authority lives in Governance, not in the client. Resolve
    # the chain + the caller's editor right ONCE, then stamp each row with the actions
    # this (row, caller) may take — the FE renders the set and derives nothing from
    # ``status``. ``kb.admin`` readers (no ``kb.faq.edit``) get an empty set per row.
    is_editor = authorize(p, EDIT).allow
    with kbdb.kb_connection() as conn:
        rows = faq_store.list_faq(
            conn, tenant_id, status=status, origin=origin, search=q,
            needs_review=needs_review, document_id=document_id, category_id=category_id,
            needs_dup_review=needs_dup_review, limit=kbdb.clamp_limit(limit))
        # Each row's buttons come from ITS category chain — the one the transition
        # endpoints enforce (TD-0710). Tolerant ``load_chain``: a list is a report.
        chains: dict = {}
        for row in rows:
            cat = faq_approval.category_of_row(row)
            if cat not in chains:
                chains[cat] = faq_approval.load_chain(conn, tenant_id, category_id=cat)
            row["allowed_actions"] = faq_store.allowed_actions(
                row, chains[cat], p.roles, is_editor=is_editor)
    return {"faq": rows, "retract_threshold": threshold,
            "retract_window_days": window,
            "statuses": list(faq_store.FAQ_STATUSES),
            "actions": list(faq_store.FAQ_ACTIONS)}
