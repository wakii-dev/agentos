"""One page of ``GET /approvals`` (spec approvals-pagination-expiry R-3 / R-4 / R-5 / R-6 / R-9).

Harness component: **Context** (the read side of the approvals inbox). Pure functions over the
rows the visibility pipeline already let the caller see — they only ORDER, CUT and LABEL rows,
never add one (the who-sees-what rule stays in ``_approval_visibility`` / ``_approval_scope``).

* :func:`with_expiry` — ``expiring_soon`` on a pending row within
  ``APPROVAL_EXPIRING_SOON_HOURS`` of its ``expires_at``; ``cancel_reason`` on a cancelled row
  (``expired`` when ``approval_expiry`` closed it, else ``run_ended``).
* :func:`expiring_first` — the pending rows about to expire move to the top, keeping the
  order of each group (the user's sort applies inside each).
* :func:`page` — ``limit`` rows after an opaque ``cursor`` + the next cursor (``None`` at the
  end), per ``docs/conventions/api-contract.md`` §Pagination (cursor, never offset). The cursor
  names the last row's ``approval_id`` and its sort instant, so a row that disappeared between
  two reads still resumes at the right place.

Enrichment (labels, editable inputs, readiness, scan block) runs on the page only, which is
what keeps the list fast whatever the size of the history.
"""
from __future__ import annotations

import base64
import binascii
import json
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Mapping, Sequence

from fastapi import Query

from ._approval_filters import instant_of
from ._approval_sort import sort_key
from .config_run_limits import APPROVALS_PAGE_MAX

#: ``limit`` of ``GET /approvals`` — a real ``None`` default (like ``QueryList``), so the route
#: stays callable directly in tests; FastAPI bounds it to 1..APPROVALS_PAGE_MAX (else 422).
PageLimit = Annotated[int | None, Query(ge=1, le=APPROVALS_PAGE_MAX)]

#: Values of ``state`` (``GET /approvals?status=all&state=…``, the «Tất cả» status filter).
STATES = ("approved", "rejected", "cancelled")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def with_expiry(rows: Sequence[dict], *, now: datetime | None = None) -> list[dict]:
    """``rows`` with ``expiring_soon`` (pending) / ``cancel_reason`` (cancelled) added."""
    from services.api.config_run_limits import APPROVAL_EXPIRING_SOON_HOURS
    from services.runtime.approval_expiry import EXPIRED_DECIDER

    soon = (now or _now()) + timedelta(hours=APPROVAL_EXPIRING_SOON_HOURS)
    out: list[dict] = []
    for row in rows:
        status = str(row.get("status") or "")
        if status == "pending":
            due = instant_of(row.get("expires_at"))
            row = {**row, "expiring_soon": bool(due is not None and due <= soon)}
        elif status == "cancelled":
            reason = "expired" if row.get("decided_by") == EXPIRED_DECIDER else "run_ended"
            row = {**row, "cancel_reason": reason}
        out.append(row)
    return out


def expiring_first(rows: Sequence[dict]) -> list[dict]:
    """Pending rows about to expire first, every group in its own order (R-4)."""
    soon = [r for r in rows if r.get("expiring_soon")]
    return soon + [r for r in rows if not r.get("expiring_soon")] if soon else list(rows)


def only_states(rows: Sequence[dict], states: Sequence[str] | None) -> list[dict]:
    """Rows whose status is one of ``states`` (``None``/empty ⇒ all rows)."""
    wanted = {s for s in (states or ()) if s}
    return [r for r in rows if str(r.get("status") or "") in wanted] if wanted else list(rows)


def _encode(row: Mapping[str, Any]) -> str:
    at = sort_key(row)
    raw = json.dumps({"id": str(row.get("approval_id") or ""),
                      "at": at.isoformat() if at else None}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> dict | None:
    """The cursor's ``{id, at}``; ``None`` for no cursor. Raises ``ValueError`` when unreadable."""
    if not cursor:
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        data = json.loads(raw)
    except (binascii.Error, ValueError, UnicodeDecodeError) as exc:
        raise ValueError("unreadable cursor") from exc
    if not isinstance(data, dict) or not str(data.get("id") or ""):
        raise ValueError("unreadable cursor")
    return data


def _start(rows: Sequence[dict], mark: dict, newest_first: bool) -> int:
    """Index of the first row after ``mark`` in ``rows``."""
    ids = [str(r.get("approval_id") or "") for r in rows]
    if mark["id"] in ids:
        return ids.index(mark["id"]) + 1
    at = instant_of(mark.get("at"))  # the row vanished: resume by its instant
    if at is None:
        return len(rows)
    for i, row in enumerate(rows):
        key = sort_key(row)
        if key is not None and ((key < at) if newest_first else (key > at)):
            return i
    return len(rows)


def page(rows: Sequence[dict], *, limit: int, cursor: str | None,
         newest_first: bool = True) -> tuple[list[dict], str | None]:
    """``(limit rows after cursor, next cursor or None)`` over the already-ordered ``rows``."""
    mark = decode_cursor(cursor)
    start = _start(rows, mark, newest_first) if mark else 0
    items = list(rows[start:start + limit])
    more = start + limit < len(rows)
    return items, (_encode(items[-1]) if items and more else None)


def parse_states(state: Sequence[str] | None, cursor: str | None) -> list[str]:
    """Validate ``state`` (each one of :data:`STATES`) and ``cursor`` (readable); raises the
    canonical 422 ``VALIDATION_ERROR`` problem of the approvals filter otherwise."""
    from ._approval_filters import _invalid

    bad: dict[str, str] = {}
    states = [s for s in (str(v or "").strip() for v in (state or ())) if s]
    if any(s not in STATES for s in states):
        bad["state"] = "unknown_value"
    try:
        decode_cursor(cursor)
    except ValueError:
        bad["cursor"] = "unreadable"
    if bad:
        raise _invalid(bad)
    return states


__all__ = ["PageLimit", "STATES", "decode_cursor", "parse_states", "expiring_first", "only_states", "page", "with_expiry"]
