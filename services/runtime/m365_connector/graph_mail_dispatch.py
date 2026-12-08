"""Mail-dispatch operations of the Graph adapter (spec mail-worker R-13, R-16, T-2).

STDLIB ONLY. Mixed into :class:`~.graph_adapter.GraphM365Connector`; uses its ``_call``,
``_json`` and ``_items`` plumbing so status mapping, metrics and the token seam stay one
path.

Exactly-once send rests on the mailbox, not on a ledger: the draft carries the caller's
``dispatch_id`` as a single-value extended property (``graph_paths``), so
:meth:`find_dispatch` can tell "already sent" from "draft left behind" after a crash.
"""
from __future__ import annotations

import base64
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from .connector import M365Error
from .graph_paths import (
    conversation_filter,
    dispatch_filter,
    dispatch_property,
    folder_messages_path,
    messages_path,
    send_draft_path,
)
from .models import (
    DispatchResult,
    DraftRequest,
    M365InputError,
    ReplyMessage,
    require_aware,
    to_graph_utc_text,
)

#: The reads ask for Mail.ReadWrite, not Mail.Read: the mail app is consented for
#: Mail.ReadWrite + Mail.Send only, and Entra matches scope names exactly (a Mail.Read
#: request fails AADSTS65001 although Mail.ReadWrite covers reading). One consent set.
DISPATCH_SCOPES: dict[str, tuple[str, ...]] = {
    "create_draft": ("Mail.ReadWrite",),
    "send_draft": ("Mail.Send",),
    "find_dispatch": ("Mail.ReadWrite",),
    "list_conversation": ("Mail.ReadWrite",),
}
_DISPATCH_SELECT = "id,conversationId,internetMessageId,sentDateTime,isDraft"
_REPLY_SELECT = ("id,from,receivedDateTime,internetMessageId,uniqueBody,"
                 "internetMessageHeaders")
CONVERSATION_PAGE = 50


def _recipients(addresses: tuple[str, ...]) -> list[dict[str, Any]]:
    return [{"emailAddress": {"address": a}} for a in addresses]


def draft_payload(request: DraftRequest) -> dict[str, Any]:
    """JSON body of ``POST messages`` for a tracked draft."""
    payload: dict[str, Any] = {
        "subject": request.subject,
        "body": {"contentType": "HTML" if request.content_type == "html" else "Text",
                 "content": request.body},
        "toRecipients": _recipients(request.to),
        "singleValueExtendedProperties": [dispatch_property(request.dispatch_id)],
    }
    if request.cc:
        payload["ccRecipients"] = _recipients(request.cc)
    if request.attachments:
        payload["attachments"] = [{
            "@odata.type": "#microsoft.graph.fileAttachment",
            "name": a.name, "contentType": a.content_type,
            "contentBytes": base64.b64encode(a.content).decode("ascii"),
        } for a in request.attachments]
    return payload


class GraphMailDispatchMixin:
    """Draft → send → find → read-thread on Microsoft Graph v1.0."""

    async def create_draft(self, request: DraftRequest, *, mailbox: str | None = None) -> str:
        # Not retried: a lost 201 would leave a second draft with the same dispatch_id.
        result = await self._call(  # type: ignore[attr-defined]
            "create_draft", "POST", messages_path(mailbox, self._mode),  # type: ignore[attr-defined]
            json=draft_payload(request), expect=(201,), retry=False)
        mid = str(self._json(result, "create_draft").get("id") or "")  # type: ignore[attr-defined]
        if not mid:
            raise M365Error("create_draft: response has no message id", reason="payload",
                            status=result.status_code)
        return mid

    async def send_draft(self, message_id: str, *, mailbox: str | None = None) -> None:
        await self._call(  # type: ignore[attr-defined]
            "send_draft", "POST", send_draft_path(mailbox, self._mode, message_id),  # type: ignore[attr-defined]
            expect=(202,), retry=False)

    async def _first_tagged(
        self, dispatch_id: str, mailbox: str | None, folder: str,
    ) -> dict[str, Any] | None:
        params = {"$filter": dispatch_filter(dispatch_id), "$select": _DISPATCH_SELECT,
                  "$top": 1}
        result = await self._call(  # type: ignore[attr-defined]
            "find_dispatch", "GET",
            folder_messages_path(mailbox, self._mode, folder), params=params)  # type: ignore[attr-defined]
        items = self._items(result, "find_dispatch")  # type: ignore[attr-defined]
        return dict(items[0]) if items else None

    async def find_dispatch(
        self, dispatch_id: str, *, mailbox: str | None = None,
    ) -> DispatchResult:
        did = str(dispatch_id or "").strip()
        if not did:
            raise M365InputError("dispatch_id is required")
        sent = await self._first_tagged(did, mailbox, "sentitems")
        if sent is not None:
            return DispatchResult(
                status="sent", message_id=str(sent.get("id") or ""),
                conversation_id=str(sent.get("conversationId") or ""),
                internet_message_id=str(sent.get("internetMessageId") or ""),
                sent_at=str(sent.get("sentDateTime") or ""))
        draft = await self._first_tagged(did, mailbox, "drafts")
        if draft is not None:
            return DispatchResult(
                status="pending", message_id=str(draft.get("id") or ""),
                conversation_id=str(draft.get("conversationId") or ""))
        return DispatchResult(status="not_found")

    def _check_cursor(self, cursor: str) -> str:
        parts = urlsplit(cursor)
        base = urlsplit(self._base)  # type: ignore[attr-defined]
        if (parts.scheme, parts.netloc) != (base.scheme, base.netloc) or \
                not parts.path.startswith(base.path + "/"):
            raise M365InputError("cursor is not a Graph next-page link")
        return cursor[len(self._base):]  # type: ignore[attr-defined]

    async def list_conversation(
        self, conversation_id: str, since: datetime, until: datetime, *,
        cursor: str | None = None, mailbox: str | None = None,
    ) -> tuple[list[ReplyMessage], str | None]:
        cid = str(conversation_id or "").strip()
        if not cid:
            raise M365InputError("conversation_id is required")
        start, end = require_aware(since, "since"), require_aware(until, "until")
        if end <= start:
            raise M365InputError("until must be after since")
        if cursor:
            # @odata.nextLink already carries every query option.
            path, params = self._check_cursor(cursor), None
        else:
            path = messages_path(mailbox, self._mode)  # type: ignore[attr-defined]
            params = {
                "$filter": conversation_filter(
                    cid, to_graph_utc_text(start), to_graph_utc_text(end)),
                "$select": _REPLY_SELECT, "$top": CONVERSATION_PAGE,
            }
        result = await self._call(  # type: ignore[attr-defined]
            "list_conversation", "GET", path, params=params,
            headers={"Prefer": 'outlook.body-content-type="text"'})
        data = self._json(result, "list_conversation")  # type: ignore[attr-defined]
        value = data.get("value")
        if not isinstance(value, list):
            raise M365Error("list_conversation: response has no 'value' array",
                            reason="payload", status=result.status_code)
        rows = [ReplyMessage.from_graph(v) for v in value if isinstance(v, dict)]
        nxt = data.get("@odata.nextLink")
        return rows, (str(nxt) if nxt else None)
