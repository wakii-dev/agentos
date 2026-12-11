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
    needs_dup_review: bool | None, limit: int, review_state: list[str] | None = None,
) -> dict:
    """Build the ``GET /kb/faq`` response: the filtered rows, each stamped with the
    server's ``allowed_actions`` verdict (R-25 / R-12), plus the status + action
    vocabularies the FE echoes without spelling.

    An unknown ``status`` filter is rejected rather than silently returning everything:
    an empty list for a typo'd filter is readable, a full list is a lie.

    ``review_state`` (#3102) — the states the Portal shows (R-2), any of. The state is
    computed per row from its chain, so it cannot be one SQL predicate: SQL narrows to
    the statuses those states can have, then the rows are stamped and kept page by page
    until ``limit`` rows match — the filter runs BEFORE the cut, whatever the tenant size.
    """
    from services.runtime.knowledge import faq_actions, faq_lifecycle, faq_review_state, faq_store

    from . import _kb_db as kbdb
    from ._kb_faq_http import invalid_status
    from .auth import tenant_of
    from .authz_evaluator import authorize

    if status and status not in faq_store.FAQ_STATUSES:
        raise invalid_status(faq_store.FAQ_STATUSES)
    states = tuple(review_state or ())
    if any(s not in faq_review_state.REVIEW_STATES for s in states):
        raise invalid_status(faq_review_state.REVIEW_STATES, field="review_state")
    threshold, window = faq_lifecycle.thresholds()
    tenant_id = tenant_of(p)
    # R-25/R-12: the button authority lives in Governance, not in the client. Resolve
    # the chain + the caller's editor right ONCE, then stamp each row with the actions
    # this (row, caller) may take — the FE renders the set and derives nothing from
    # ``status``. ``kb.admin`` readers (no ``kb.faq.edit``) get an empty set per row.
    is_editor = authorize(p, EDIT).allow
    want = kbdb.clamp_limit(limit)
    page = kbdb.MAX_LIST_LIMIT if states else want
    rows: list[dict] = []
    seen: set[int] = set()
    offset = 0
    with kbdb.kb_connection() as conn:
        while len(rows) < want:
            batch = faq_store.list_faq(
                conn, tenant_id, status=status, origin=origin, search=q,
                needs_review=needs_review, document_id=document_id, category_id=category_id,
                needs_dup_review=needs_dup_review, limit=page, offset=offset,
                statuses=faq_review_state.statuses_for(states) if states else None)
            # Each row's buttons come from ITS category chain + department — the facts the
            # transition endpoints enforce (TD-0710; spec kb-doc-faq-lifecycle R-4/D-4).
            faq_actions.actions_for_rows(conn, tenant_id, batch, actor=p.username,
                                         roles=p.kb_claims, is_editor=is_editor)
            for row in batch:
                # ``seen``: a row updated between two pages can come back at a later offset.
                if row["id"] not in seen and (
                        not states or faq_review_state.in_states(row["review_state"], states)):
                    seen.add(row["id"])
                    rows.append(row)
            offset += len(batch)
            if not states or len(batch) < page:
                break
    rows = rows[:want]
    return {"faq": rows, "retract_threshold": threshold,
            "retract_window_days": window,
            "statuses": list(faq_store.FAQ_STATUSES),
            "actions": list(faq_store.FAQ_ACTIONS)}
