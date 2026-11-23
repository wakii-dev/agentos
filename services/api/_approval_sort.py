"""Display order of the approvals list (spec approvals-filter-v2 R-5, #2309).

Harness component: **Validation** (an unknown ``sort`` is refused 422 by ``parse_filter_params``,
never ignored) over the read side of **Governance** (it only RE-ORDERS rows the caller may
already see; it never adds or drops one).

One pure function, :func:`sort_approvals`, applied in ``GET /approvals`` AFTER the visibility
pipeline, the cross-tenant merge (which always returns newest first) and the filter, so the
order is right for merged rows too. No ``sort`` ⇒ the very same list back: every caller that
does not ask keeps the historical order byte for byte.

The key is chosen per ROW, not per tab: a settled approval (``terminal``) is placed by when it
was decided, anything else by when it was raised. So "Chờ duyệt" orders like before, the decided
tabs by decision date and "Tất cả" is one mixed timeline. Generic for every workflow (G0).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping, Sequence

from ._approval_filters import instant_of


def sort_key(row: Mapping[str, Any]) -> datetime | None:
    """When ``row`` counts as having happened; ``None`` if no readable time is on the row.

    settled → ``decided_at`` else ``surfaced_at`` else ``created_at``;
    otherwise → ``surfaced_at`` else ``created_at`` (the store's own list order)."""
    names = ("surfaced_at", "created_at")
    if row.get("terminal"):
        names = ("decided_at", *names)
    for name in names:
        at = instant_of(row.get(name))
        if at is not None:
            return at
    return None


def sort_approvals(rows: Sequence[dict], order: str | None) -> list[dict]:
    """``rows`` ordered ``newest`` / ``oldest`` first; ties break on ``approval_id`` (so the two
    orders are exact mirrors); a row with no readable time goes last in BOTH orders. ``None``
    (no ``sort`` asked) returns ``rows`` itself, untouched."""
    if order is None:
        return rows  # type: ignore[return-value]  # the caller's own list
    dated: list[tuple[datetime, str, dict]] = []
    undated: list[dict] = []
    for row in rows:
        at = sort_key(row)
        if at is None:
            undated.append(row)
        else:
            dated.append((at, str(row.get("approval_id") or ""), row))
    dated.sort(key=lambda item: (item[0], item[1]), reverse=(order == "newest"))
    return [item[2] for item in dated] + undated


__all__ = ["sort_approvals", "sort_key"]
