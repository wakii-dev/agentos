"""``requester_version`` operation — the item version a ticket hand-off is deduped by
(GitLab #2345, spec ams-use-case-contract R-4).

Jira ``updated`` moves on EVERY change — a comment AgentOS wrote, an assignee / PL / Monitor /
priority edit by AMS — so using it as the ``item_version`` of ``workflow_handoff`` re-ran a use
case the ticket had already been handed to. The version is instead the moment of the last change
the REQUESTER made, so only the requester can ask for a re-run:

- ``requester_activity`` — the newest comment / attachment of the reporter
  (:func:`._requester_activity.requester_activity`, the one rule ``comment_staleness`` uses);
- ``reopen``             — the ticket is in a Re-Open status: ``updated`` (a Re-Open must run again;
  no changelog needed);
- ``created``            — no requester activity yet: the ticket's own ``created``;
- ``updated_fallback``   — nothing determinable (no reporter, an attachment without owner/time,
  no ``created``): ``updated``, the pre-#2345 behaviour (FAIL-SAFE: re-run rather than miss the
  requester; visible in ``version_reason``).

Per input row (``key``, ``reporter`` / ``reporter_name``, ``comments``, ``attachments``,
``created``, ``updated``, ``status``, ``reopen_cfg`` = rows ``{status}`` of the
Re-Open status table) adds ``version`` (the ISO text of that moment) and ``version_reason``.
Deterministic: no clock, no LLM.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd

from ._comment_staleness_text import _parse_instant
from ._requester_activity import _clean, requester_activity, username
from .base import OpContext, OperationError, register

KIND = "requester_version"
REQUESTER_ACTIVITY, REOPEN, CREATED, UPDATED_FALLBACK = (
    "requester_activity", "reopen", "created", "updated_fallback")


def _list(record: dict, field: str) -> list:
    value = record.get(field)
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return []
    if not isinstance(value, (list, tuple)):
        raise OperationError(f"{KIND}: ticket {record.get('key')!r} {field} must be a list, "
                             f"got {type(value).__name__}", kind=KIND)
    return list(value)


def _is_reopen(record: dict) -> bool:
    status = _clean(record.get("status"))
    return status is not None and any(
        isinstance(r, dict) and _clean(r.get("status")) == status
        for r in _list(record, "reopen_cfg"))


def pick_version(record: dict) -> tuple[str, str]:
    """``(version, reason)`` of ONE ticket record (see the module docstring)."""
    updated = _clean(record.get("updated")) or ""
    if _is_reopen(record):
        return updated, REOPEN
    requester = username(record, "reporter")
    if not requester:
        return updated, UPDATED_FALLBACK
    newest: tuple[dt.datetime, str] | None = None
    for at, raw in requester_activity(_list(record, "comments"), _list(record, "attachments"),
                                      requester):
        if at is None or raw is None:
            return updated, UPDATED_FALLBACK  # unknown owner/time ⇒ the requester's (fail-safe)
        if newest is None or at > newest[0]:
            newest = (at, raw)
    if newest is not None:
        return newest[1], REQUESTER_ACTIVITY
    created = _clean(record.get("created"))
    if created is None:
        return updated, UPDATED_FALLBACK
    _parse_instant(created, field="ticket.created")  # fail loud on a value the engine cannot order
    return created, CREATED


@register(KIND)
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    if not isinstance(data, pd.DataFrame):
        raise OperationError(f"{KIND} expects a DataFrame, got {type(data).__name__}", kind=KIND)
    picked = [pick_version(r) for r in data.to_dict(orient="records")]
    return data.assign(version=[v for v, _ in picked], version_reason=[r for _, r in picked])
