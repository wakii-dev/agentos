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

``params.mode = "content"`` (#2375, spec ams-ticket-content-version R-1 / R-2 / R-3) — the
person-based guess above misses an edit of the description, a comment by the Monitor or a
colleague, an image sent by someone else. In this mode the version is a FINGERPRINT of the
ticket's content: ``"sha256:" + hex SHA-256`` of the canonical JSON (``sort_keys``) of the
``summary``, the ``description`` (``\\r\\n`` → ``\\n``, every line right-stripped, stripped),
the sorted attachment ids and the ``(id, body)`` of every comment sorted by id — WITHOUT what
AgentOS wrote itself (``version_reason`` = ``content``). What AgentOS wrote is read from its
own ledger (:mod:`._platform_writes`, needs ``ctx.extra['store']`` + tenant — fail-closed),
plus the optional row lists ``agentos_comment_ids`` / ``agentos_attachment_ids``; an
attachment whose filename matches ``params.evidence_file_pattern`` (the evidence files a
process attaches, #2360) is AgentOS's too. A comment without an ``id`` is matched by the
``created`` moment the comment tool returned. A Re-Open (``version_reason`` = ``reopen``) keeps
the fingerprint and adds the ticket's ``updated``: ``sha256:<hex>@<updated>`` (AD-11), so the
Re-Open re-runs once and the scan after the status moves on finds the same content. Assignee /
PL / Monitor / priority / status are not in the fingerprint.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re

import pandas as pd

from services.runtime.specs.expr_text import _regex_match

from ._platform_writes import PlatformWrites, read_platform_writes
from ._comment_staleness_text import _parse_instant
from ._requester_activity import _clean, requester_activity, username
from .base import OpContext, OperationError, register

KIND = "requester_version"
REQUESTER_ACTIVITY, REOPEN, CREATED, UPDATED_FALLBACK = (
    "requester_activity", "reopen", "created", "updated_fallback")
#: ``params.mode`` values; ``requester`` (the default) is the #2345 behaviour.
MODE_REQUESTER, MODE_CONTENT = "requester", "content"
CONTENT = "content"          # ``version_reason`` of a content fingerprint
HASH_PREFIX = "sha256:"
#: Re-Open in content mode: ``<fingerprint>@<updated>`` (AD-11) — the hand-off re-runs on the
#: moment, and the content part stays comparable once the ticket leaves Re-Open.
REOPEN_SEPARATOR = "@"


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


def _text(value: object) -> str:
    """Normalised text: ``\\r\\n`` / ``\\r`` → ``\\n``, every line right-stripped, stripped."""
    raw = _clean(value)
    if raw is None:
        return ""
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).strip()


def _id_set(record: dict, field: str) -> set[str]:
    return {t for t in (_clean(v) for v in _list(record, field)) if t}


def _moment(value: object) -> dt.datetime | None:
    try:
        return _parse_instant(value, field="comment.created")
    except OperationError:
        return None


def content_version(record: dict, *, writes: PlatformWrites | None = None,
                    evidence_pattern: str | None = None) -> tuple[str, str]:
    """``(version, reason)`` of ONE ticket in content mode (module docstring, #2375).
    A Re-Open ticket keeps its fingerprint and adds ``@<updated>`` (AD-11)."""
    writes = writes or PlatformWrites()
    bot_comments = set(writes.comment_ids) | _id_set(record, "agentos_comment_ids")
    bot_attachments = set(writes.attachment_ids) | _id_set(record, "agentos_attachment_ids")
    attachments: list[str] = []
    for a in _list(record, "attachments"):
        if not isinstance(a, dict):
            continue
        aid, name = _clean(a.get("id")) or "", _clean(a.get("filename")) or ""
        if aid in bot_attachments or (evidence_pattern and name
                                      and _regex_match(name, evidence_pattern)):
            continue
        # no id (a source that does not send it): the file's name + time stand in for it
        attachments.append(aid or f"~{name}@{_clean(a.get('created')) or ''}")
    comments: list[list[str]] = []
    for c in _list(record, "comments"):
        if not isinstance(c, dict):
            continue
        cid = _clean(c.get("id")) or ""
        if cid in bot_comments:
            continue
        created = _clean(c.get("created")) or ""
        if not cid and _moment(created) in writes.comment_moments:
            continue
        comments.append([cid, "" if cid else created, _text(c.get("body"))])
    canonical = json.dumps(
        {"summary": _text(record.get("summary")), "description": _text(record.get("description")),
         "attachments": sorted(attachments), "comments": sorted(comments)},
        sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    digest = HASH_PREFIX + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if _is_reopen(record):
        return f"{digest}{REOPEN_SEPARATOR}{_clean(record.get('updated')) or ''}", REOPEN
    return digest, CONTENT


def _evidence_pattern(params: dict) -> str | None:
    pattern = params.get("evidence_file_pattern")
    if pattern is None or pattern == "":
        return None
    if not isinstance(pattern, str):
        raise OperationError(f"{KIND}: evidence_file_pattern must be a regex string", kind=KIND)
    try:
        re.compile(pattern)
    except re.error as exc:
        raise OperationError(f"{KIND}: evidence_file_pattern {pattern!r} is not a valid "
                             f"regex: {exc}", kind=KIND) from exc
    return pattern


def _ledger(records: list[dict], ctx: OpContext) -> dict[str, PlatformWrites]:
    """What AgentOS wrote on each ticket of the frame — fail-closed without the store: a
    fingerprint that counts the bot's own comments would re-run the use case on every poll."""
    extra = ctx.extra or {}
    store = extra.get("store")
    tenant_id = str(extra.get("tenant_id") or extra.get("tenant_of") or "").strip()
    if store is None or not tenant_id:
        raise OperationError(f"{KIND}: mode 'content' needs the store and tenant to read what "
                             "AgentOS wrote on the ticket", kind=KIND)
    keys = [k for k in (_clean(r.get("key")) for r in records) if k]
    return read_platform_writes(store, tenant_id=tenant_id, issue_keys=keys)


@register(KIND)
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    if not isinstance(data, pd.DataFrame):
        raise OperationError(f"{KIND} expects a DataFrame, got {type(data).__name__}", kind=KIND)
    mode = (params or {}).get("mode") or MODE_REQUESTER
    if mode not in (MODE_REQUESTER, MODE_CONTENT):
        raise OperationError(f"{KIND}: mode must be {MODE_REQUESTER!r} or {MODE_CONTENT!r}, "
                             f"got {mode!r}", kind=KIND)
    records = data.to_dict(orient="records")
    if mode == MODE_REQUESTER:
        picked = [pick_version(r) for r in records]
    else:
        pattern = _evidence_pattern(params or {})
        ledger = _ledger(records, ctx) if records else {}
        picked = [content_version(r, writes=ledger.get(_clean(r.get("key")) or ""),
                                  evidence_pattern=pattern) for r in records]
    return data.assign(version=[v for v, _ in picked], version_reason=[r for _, r in picked])
