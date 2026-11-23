"""The ONE rule of "what the requester did on a ticket", shared by ``comment_staleness``
(awaiting-requester, R-5) and ``requester_version`` (#2345): a comment by the reporter, or an
attachment whose ``author_name`` is the reporter. Pure, no I/O."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator

from ._comment_staleness_text import _parse_instant


def _clean(value: object) -> str | None:
    """A username / text or ``None`` (empty, missing and pandas NaN all collapse to None)."""
    if value is None or (isinstance(value, float) and value != value):
        return None
    text = str(value).strip()
    return text or None


def username(row: dict, field: str) -> str | None:
    """The Jira USERNAME of ``row[field]``: ``<field>_name`` when the row carries it (the
    aegis ``jira_get_issue`` contract: ``assignee`` = display name, ``assignee_name`` =
    username), else ``field`` itself. A mention ``[~x]`` and the routing compare
    usernames (OQ-3); a display name tags no one (GitLab #1822)."""
    return _clean(row.get(f"{field}_name")) or _clean(row.get(field))


def requester_activity(comments: list, attachments: list,
                       requester: str) -> Iterator[tuple[dt.datetime | None, str | None]]:
    """Lazily yield ``(instant, raw created text)`` of every action of ``requester``: its
    comments first, then its attachments. An attachment missing ``author_name`` or
    ``created`` has no determinable owner/time: it yields ``(None, None)`` (FAIL-SAFE — the
    caller treats it as the requester's, never as proof of silence). ``author`` (the DISPLAY
    name) is never compared with the reporter's username — it would be silently wrong."""
    for c in comments:
        if isinstance(c, dict) and username(c, "author") == requester:
            raw = c.get("created")
            yield _parse_instant(raw, field="comment.created"), str(raw).strip()
    for a in attachments:
        if not isinstance(a, dict):
            continue
        author, added = _clean(a.get("author_name")), _clean(a.get("created"))
        if author is None or added is None:
            yield None, None
        elif author == requester:
            yield _parse_instant(added, field="attachment.created"), added
