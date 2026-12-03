"""The ``GET /approvals`` read pipeline (spec approvals-pagination-expiry R-4…R-9).

Order of work — cheap first, costly only on what is returned:

1. visible rows (``routes_approvals._visible_rows``: tenant + who-may-see rules), the filter
   and the user's sort (``FilterParams.select``) — over the whole visible set;
2. ``state`` (the «Tất cả» status filter), expiry labels;
3. with ``limit``: cut ONE page after ``cursor`` — the envelope ``{items, next_cursor}``
   (plain sort, so the cursor resumes right); without it, expiring-soon rows go first;
   without ``limit``: the whole list as a plain array, byte-compatible with every caller that
   never asked for a page (Cowork inbox, notification feed, e2e — R-9);
4. enrichment (scan block, editable inputs, names, PAT readiness) on the returned rows only.
"""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Sequence

from ._approval_page import expiring_first, only_states, page, with_expiry


async def read_list(store: Any, p: Any, rows: list[dict], *, f: Any,
                    states: Sequence[str] | None, limit: int | None, cursor: str | None,
                    token: str | None) -> list[dict] | dict:
    """Steps 2–4 over the visible ``rows`` (step 1 is the caller's)."""
    rows = with_expiry(only_states(f.select(rows), states))
    nxt: str | None = None
    if limit is None:
        rows = expiring_first(rows)  # the whole list: about-to-expire cards on top (R-4)
    else:  # a page keeps the plain sort the cursor resumes on (expiring_first would break it)
        rows, nxt = page(rows, limit=limit, cursor=cursor, newest_first=f.sort != "oldest")
    rows = await enrich(store, p, rows, token=token)
    return rows if limit is None else {"items": rows, "next_cursor": nxt}


async def enrich(store: Any, p: Any, rows: list[dict], *, token: str | None) -> list[dict]:
    """What a card shows beyond the row: scan block (R-12), editable inputs (R-10), the names
    of their codes (read AS the approver), the acting person's PAT readiness (#2156)."""
    from ._approval_actor_ready import with_actor_readiness
    from ._approval_options import with_editable_inputs
    from ._approval_visibility import with_scan_labels
    from .authz_evaluator import authorize

    # sync DB reads (a run/definition/steps lookup per pending row): off the event loop (#2711)
    scanned = await asyncio.to_thread(with_scan_labels, store, p, rows)
    rows = await asyncio.to_thread(with_editable_inputs, store, scanned)
    if authorize(p, "approvals.decide", _telemetry=False).allow:
        from ._approval_labels import attach_labels  # approval-picker-dropdown R-7

        rows = await attach_labels(store, rows, token=token, sub=str(p.username))
    return await asyncio.to_thread(with_actor_readiness, store, rows)


ReadList = Callable[..., Awaitable[Any]]

__all__ = ["enrich", "read_list"]
