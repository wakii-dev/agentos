"""``GET /kb/faq`` list assembly — the chain resolution + per-row ``allowed_actions``
stamping + response envelope.

Split out of :mod:`services.api.routes_kb_faq` for the 400-LOC route budget
(rules.md §6.2) — **NOT** a second read path. The route in ``routes_kb_faq`` keeps its
decorator, permission dependency and docstring; it delegates only the body to
:func:`list_faq_response` here, so there is still exactly one ``GET /kb/faq``.
"""
from __future__ import annotations

from fastapi import Query

from ._kb_faq_http import EDIT

__all__ = ["LifecycleQuery", "list_faq_response"]

#: Pages of ``MAX_LIST_LIMIT`` rows one request may read while a lifecycle filter rechecks
#: rows in Python (#3106). Reached ⇒ the answer says ``truncated`` instead of scanning on:
#: a filter that matches a handful of rows among tens of thousands must not pin a request.
MAX_SCAN_PAGES = 10


class LifecycleQuery:
    """The lifecycle filters of ``GET /kb/faq`` as query parameters (R-50; #3102, #3112) —
    one dependency, so the route file does not grow a parameter per filter."""

    def __init__(
        self, review_state: list[str] | None = Query(default=None),
        origin_kind: str | None = None, cancel_by: str | None = None,
        cancel_reason_code: str | None = None, gate_overridden: bool | None = None,
        proposed_cancel: bool | None = None, display_code: str | None = None,
    ) -> None:
        from services.runtime.knowledge.faq_list_filter import LifecycleFilter

        self.filter = LifecycleFilter(
            review_states=tuple(review_state or ()), origin_kind=origin_kind or None,
            cancel_by=cancel_by or None, cancel_reason_code=cancel_reason_code or None,
            gate_overridden=bool(gate_overridden), proposed_cancel=bool(proposed_cancel),
            display_code=display_code or None)


def list_faq_response(
    p, *, status: str | None, origin: str | None, needs_review: bool | None,
    document_id: int | None, category_id: int | None, q: str | None,
    needs_dup_review: bool | None, limit: int, lifecycle: LifecycleQuery | None = None,
) -> dict:
    """Build the ``GET /kb/faq`` response: the filtered rows, each stamped with the
    server's ``allowed_actions`` verdict (R-25 / R-12), plus the status + action
    vocabularies the FE echoes without spelling.

    An unknown ``status`` filter is rejected rather than silently returning everything:
    an empty list for a typo'd filter is readable, a full list is a lie.

    ``lifecycle`` (#3102, #3112) — the filters of :class:`LifecycleQuery`, applied BEFORE
    the cut at ``limit``, whatever the tenant size. SQL does what it can express; the two
    verdicts computed per row (displayed state, proposed cancel) are rechecked on the
    stamped rows, page by page, until ``limit`` rows match or :data:`MAX_SCAN_PAGES` is
    read. ``truncated`` in the answer = more rows may exist than were returned.
    """
    from services.runtime.knowledge import faq_actions, faq_lifecycle, faq_store
    from services.runtime.knowledge.faq_list_filter import LifecycleFilter

    from . import _kb_db as kbdb
    from ._kb_faq_http import invalid_status
    from .auth import tenant_of
    from .authz_evaluator import authorize

    if status and status not in faq_store.FAQ_STATUSES:
        raise invalid_status(faq_store.FAQ_STATUSES)
    flt = lifecycle.filter if lifecycle is not None else LifecycleFilter()
    bad = flt.invalid()
    if bad is not None:
        raise invalid_status(bad[1], field=bad[0])
    threshold, window = faq_lifecycle.thresholds()
    tenant_id = tenant_of(p)
    # R-25/R-12: the button authority lives in Governance, not in the client. Resolve
    # the chain + the caller's editor right ONCE, then stamp each row with the actions
    # this (row, caller) may take — the FE renders the set and derives nothing from
    # ``status``. ``kb.admin`` readers (no ``kb.faq.edit``) get an empty set per row.
    is_editor = authorize(p, EDIT).allow
    want = kbdb.clamp_limit(limit)
    page = kbdb.MAX_LIST_LIMIT if flt.rechecks else want
    extra = flt.where()
    rows: list[dict] = []
    seen: set[int] = set()
    offset = pages = 0
    more = False   # the last page was full: rows may exist past what was read
    with kbdb.kb_connection() as conn:
        while len(rows) < want and pages < MAX_SCAN_PAGES:
            batch = faq_store.list_faq(
                conn, tenant_id, status=status, origin=origin, search=q,
                needs_review=needs_review, document_id=document_id, category_id=category_id,
                needs_dup_review=needs_dup_review, limit=page, offset=offset, extra=extra)
            # Each row's buttons come from ITS category chain + department — the facts the
            # transition endpoints enforce (TD-0710; spec kb-doc-faq-lifecycle R-4/D-4).
            faq_actions.actions_for_rows(conn, tenant_id, batch, actor=p.username,
                                         roles=p.kb_claims, is_editor=is_editor)
            for row in batch:
                # ``seen``: a row updated between two pages can come back at a later offset.
                if row["id"] not in seen and flt.keeps(row):
                    seen.add(row["id"])
                    rows.append(row)
            offset += len(batch)
            pages += 1
            more = len(batch) == page
            if not flt.rechecks or not more:
                break
    truncated = more or len(rows) > want
    rows = rows[:want]
    return {"faq": rows, "truncated": truncated, "retract_threshold": threshold,
            "retract_window_days": window,
            "statuses": list(faq_store.FAQ_STATUSES),
            "actions": list(faq_store.FAQ_ACTIONS)}
