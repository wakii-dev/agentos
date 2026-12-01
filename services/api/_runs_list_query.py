"""Boundary validation of the optional ``GET /runs`` / ``GET /v2/runs`` filters
(spec ui-ux-polish-wave-1 R-B1, R-B7). One shared resolver, so both routes (and any
in-process caller of the handler) reject the same inputs the same way.
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import HTTPException, Query

from services.runtime.migrations._status_vocab import values as _vocab

Q_MAX_LEN = 200
WORKFLOW_ID_MAX_LEN = 200

#: Annotated aliases: plain ``None`` defaults, so a handler called directly (not through
#: FastAPI — ``routes_v2_*`` do) never receives a ``Query(...)`` object as a value.
SinceQ = Annotated[datetime | None, Query(description="ISO-8601 with timezone")]
StatusQ = Annotated[list[str] | None, Query()]
WorkflowIdQ = Annotated[str | None, Query(max_length=WORKFLOW_ID_MAX_LEN)]
TextQ = Annotated[str | None, Query(max_length=Q_MAX_LEN)]


def _bad(field: str, message: str) -> HTTPException:
    return HTTPException(422, {"error": "INVALID_RUN_FILTER", "field": field,
                               "message": message})


def run_filter_kwargs(*, since: datetime | None, status: list[str] | None,
                      workflow_id: str | None, q: str | None, mine: bool,
                      username: str) -> dict[str, Any]:
    """``list_runs`` kwargs from the raw query values; 422 on a bad ``since`` (naive),
    ``status`` (not a ``runs.status`` value) or ``q``/``workflow_id`` (too long)."""
    if since is not None and since.tzinfo is None:
        raise _bad("since", "since must be ISO-8601 with a timezone (e.g. 2026-01-31T00:00:00Z)")
    allowed = _vocab("runs", "status")
    unknown = sorted({s for s in status or () if s not in allowed})
    if unknown:
        raise _bad("status", f"unknown status {unknown}; allowed: {list(allowed)}")
    if q is not None and len(q) > Q_MAX_LEN:
        raise _bad("q", f"q must be <= {Q_MAX_LEN} characters")
    if workflow_id is not None and len(workflow_id) > WORKFLOW_ID_MAX_LEN:
        raise _bad("workflow_id", f"workflow_id must be <= {WORKFLOW_ID_MAX_LEN} characters")
    return {"since": since, "statuses": status or None, "workflow_id": workflow_id or None,
            "q": (q or "").strip() or None, "mine_username": username if mine else None}
