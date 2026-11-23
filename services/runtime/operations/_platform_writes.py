"""What AgentOS itself wrote on a ticket — the comments / attachments a content version must not
count (GitLab #2375, spec ams-ticket-content-version R-2).

A bot comment is written with the Monitor's PAT, so it stands in the Monitor's name: the
username cannot tell it from the Monitor's own comment. What AgentOS wrote is instead read
from its OWN ledger — ``tool_invocations``, the idempotency ledger every MCP call goes
through (``activities.mcp_call``, one row per call: tenant, tool, redacted arguments with
``issue_key``, redacted response with the id the tool returned). ``run_steps`` is not used:
the row of an ``mcp_call`` step stores the result but not the arguments, so it cannot say
which ticket a comment went to.

:func:`read_platform_writes` returns, per ticket key, the ids (and, for a comment, the
``created`` moment the tool returned — a fallback match when the ticket read carries no
comment id) of the ``succeeded`` calls of :data:`COMMENT_TOOLS` / :data:`ATTACHMENT_TOOLS`
in the tenant within the last :data:`LOOKBACK_DAYS` days. One parameterised query per call,
no write. Read-only.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from typing import Any

from ._comment_staleness_text import _parse_instant
from .base import OperationError

#: The MCP tools whose successful call wrote a comment / an attachment on ``issue_key``.
COMMENT_TOOLS: tuple[str, ...] = ("jira_add_comment",)
ATTACHMENT_TOOLS: tuple[str, ...] = ("jira_add_attachment",)
#: How far back the ledger is read. A ticket edited after more than 90 days of silence may
#: count an old AgentOS comment as a change once (one re-run, bounded by the daily limit).
LOOKBACK_DAYS = 90

_SQL = (
    "SELECT tool_name, request_redacted ->> 'issue_key' AS issue_key, "
    "response_redacted AS response FROM tool_invocations "
    "WHERE tenant_id = %s AND status = 'succeeded' AND tool_name = ANY(%s) "
    "AND request_redacted ->> 'issue_key' = ANY(%s) "
    "AND started_at >= NOW() - make_interval(days => %s)")


@dataclass(frozen=True)
class PlatformWrites:
    """What AgentOS wrote on ONE ticket."""

    comment_ids: frozenset[str] = frozenset()
    comment_moments: frozenset[dt.datetime] = frozenset()
    attachment_ids: frozenset[str] = frozenset()


@dataclass
class _Acc:
    comment_ids: set[str] = field(default_factory=set)
    comment_moments: set[dt.datetime] = field(default_factory=set)
    attachment_ids: set[str] = field(default_factory=set)


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _response(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}


def _add(acc: _Acc, tool: str, response: dict[str, Any]) -> None:
    if tool in COMMENT_TOOLS:
        # aegis ``jira-write``: ``{id, created}``; the template connector: ``{comment_id}``
        cid = _text(response.get("id")) or _text(response.get("comment_id"))
        if cid:
            acc.comment_ids.add(cid)
        created = _text(response.get("created"))
        if created:
            try:
                acc.comment_moments.add(_parse_instant(created, field="ledger.created"))
            except OperationError:  # an unreadable moment only loses the no-id fallback
                pass
        return
    # aegis ``jira-files-write``: ``{attachments: [{id, filename, …}]}``
    for item in response.get("attachments") or []:
        if isinstance(item, dict) and _text(item.get("id")):
            acc.attachment_ids.add(_text(item.get("id")))


def read_platform_writes(store: Any, *, tenant_id: str, issue_keys: list[str],
                        lookback_days: int = LOOKBACK_DAYS) -> dict[str, PlatformWrites]:
    """``{issue_key: PlatformWrites}`` for every key in ``issue_keys`` (empty when none)."""
    keys = sorted({k for k in (_text(k) for k in issue_keys) if k})
    if not keys:
        return {}
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary, read-only here
        rows = store._fetchall(conn, _SQL, (tenant_id, list(COMMENT_TOOLS + ATTACHMENT_TOOLS),
                                            keys, int(lookback_days)))
    acc: dict[str, _Acc] = {k: _Acc() for k in keys}
    for row in rows or []:
        key = _text(row.get("issue_key"))
        if key in acc:
            _add(acc[key], _text(row.get("tool_name")), _response(row.get("response")))
    return {k: PlatformWrites(frozenset(a.comment_ids), frozenset(a.comment_moments),
                             frozenset(a.attachment_ids)) for k, a in acc.items()}


__all__ = ["ATTACHMENT_TOOLS", "PlatformWrites", "COMMENT_TOOLS", "LOOKBACK_DAYS",
           "read_platform_writes"]
