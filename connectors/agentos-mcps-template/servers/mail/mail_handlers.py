"""Tool handlers of the mail server (spec mail-worker R-2, R-3, R-7, R-15, R-16, AD-7).

Error codes: the SDK accepts only the 10 contract codes (``contract.ERROR_CODES``), so the
spec's names travel as a stable ``[tag]`` at the start of the message, on the closest
contract code:

    recipient_not_allowed → upstream_forbidden   (To/CC outside the --allowed-domain list)
    mailbox_not_allowed   → upstream_forbidden   (list_mail_replies on another mailbox)
    ref_not_allowed       → upstream_forbidden   (a ref outside the calling tenant)

Exactly once (R-16): the mailbox is the ledger. ``find_dispatch`` first; ``sent`` ⇒ return
it, ``pending`` ⇒ send that draft, ``not_found`` ⇒ create the tagged draft and send it.
Calls for the same ``dispatch_id`` are serialised in-process (one replica, R-5).

Logs carry tool, outcome, dispatch_id and recipient count only — never an address,
subject or body (R-15).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import mimetypes
from collections.abc import Callable
from datetime import datetime
from typing import Any

from agentos_mcp_sdk.contract import ToolFailure
from agentos_mcp_sdk.refs import object_key, tenant_of
from agentos_mcp_sdk.server import CallContext, Handler
from m365_connector import M365Error, M365InputError
from m365_connector.models import DispatchResult, DraftAttachment, DraftRequest, normalize_email
from mail_config import domain_of
from mail_store import ObjectStore, tenant_ref_key

logger = logging.getLogger("agentos_mcp_mail")

REPLIES_SERVER_KEY = "mail-replies"
MAX_BODY_BYTES = 1024 * 1024
MAX_ATTACHMENT_BYTES = 3 * 1024 * 1024

_REASON_CODES = {
    "auth": "upstream_unauthorized", "consent": "upstream_forbidden",
    "not_found": "not_found", "throttled": "upstream_rate_limited",
    "transient": "upstream_unavailable", "payload": "upstream_bad_response",
    "oversize": "upstream_bad_response", "config": "internal",
}
#: Graph refused the draft itself (not a transport / auth problem) ⇒ status ``failed``.
_DRAFT_REFUSED = frozenset({"payload", "consent"})


def _fail(tag: str, code: str, message: str) -> ToolFailure:
    return ToolFailure(code, f"[{tag}] {message}")


def _graph_failure(exc: M365Error) -> ToolFailure:
    code = _REASON_CODES.get(exc.reason, "internal")
    if code == "internal":
        return ToolFailure(code, "Máy chủ thư chưa sẵn sàng (kết nối Microsoft 365).")
    return ToolFailure(code, f"Microsoft 365 từ chối hoặc không phản hồi ({exc.reason}).")


def _log(tool: str, outcome: str, dispatch_id: str = "", recipients: int = 0) -> None:
    logger.info("tool=%s outcome=%s dispatch_id=%s recipients=%d",
                tool, outcome, dispatch_id or "-", recipients)


def dispatch_output(result: DispatchResult, mailbox: str) -> dict[str, Any]:
    out: dict[str, Any] = {"status": result.status}
    if result.status in ("sent", "pending"):
        out["mailbox"] = mailbox
    for key in ("message_id", "conversation_id", "internet_message_id", "sent_at"):
        value = getattr(result, key)
        if value:
            out[key] = value
    return out


def _aware(text: str, what: str) -> datetime:
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ToolFailure("invalid_arguments", f"{what} không phải thời điểm ISO 8601.") from None
    if value.tzinfo is None:
        raise ToolFailure("invalid_arguments", f"{what} phải có múi giờ.")
    return value


def _h(value: str, n: int) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:n]


class MailTools:
    def __init__(self, *, connector: Any, allowed_domains: frozenset[str],
                 store: ObjectStore, mailbox: str,
                 bucket: str, log: Callable[..., None] = _log) -> None:
        self._conn, self._store = connector, store
        self._domains = frozenset(d.lower() for d in allowed_domains)
        self._mailbox = normalize_email(mailbox, "--mailbox")
        self._bucket, self._log = bucket, log
        self._locks: dict[str, asyncio.Lock] = {}

    # ── send_tracked_mail ────────────────────────────────────────────────────

    def _addresses(self, args: dict[str, Any], field: str) -> tuple[str, ...]:
        try:
            return tuple(dict.fromkeys(normalize_email(a, field) for a in args.get(field) or []))
        except M365InputError:
            raise ToolFailure("invalid_arguments", "Có địa chỉ người nhận không hợp lệ.") \
                from None

    def _recipients(self, args: dict[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """To and CC (from the use case), each address in an allowed domain: exact match on
        the part after ``@``, case-insensitive, checked before any Graph call."""
        to, cc = self._addresses(args, "to"), self._addresses(args, "cc")
        if not to:
            raise ToolFailure("invalid_arguments", "Thiếu người nhận (to).")
        if not all(domain_of(a) in self._domains for a in (*to, *cc)):
            raise _fail("recipient_not_allowed", "upstream_forbidden",
                        "Có người nhận ngoài tên miền được phép.")
        return to, tuple(a for a in cc if a not in to)

    async def _read(self, ref: Any, tenant: str, max_bytes: int) -> tuple[str, bytes]:
        key = tenant_ref_key(ref, tenant, self._bucket)
        return key, await self._store.get(self._bucket, key, max_bytes=max_bytes)

    async def _draft(self, args: dict[str, Any], tenant: str, to: tuple[str, ...],
                     cc: tuple[str, ...]) -> DraftRequest:
        body_key, raw = await self._read(args["body_ref"], tenant, MAX_BODY_BYTES)
        try:
            body = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ToolFailure("invalid_arguments", "Nội dung thư phải là văn bản UTF-8.") \
                from None
        html = body_key.lower().endswith((".html", ".htm"))
        atts = []
        for ref in args.get("attachments") or []:
            key, data = await self._read(ref, tenant, MAX_ATTACHMENT_BYTES)
            name = key.rsplit("/", 1)[-1]
            atts.append(DraftAttachment(name=name, content=data, content_type=(
                mimetypes.guess_type(name)[0] or "application/octet-stream")))
        try:
            return DraftRequest(dispatch_id=args["dispatch_id"], to=to, cc=cc,
                                subject=args["subject"], body=body,
                                content_type="html" if html else "text",
                                attachments=tuple(atts))
        except M365InputError as exc:
            raise ToolFailure("invalid_arguments", f"Thư không hợp lệ: {exc}") from None

    async def send_tracked_mail(self, args: dict[str, Any], call: CallContext) -> dict[str, Any]:
        did = args["dispatch_id"]
        tenant = tenant_of(call.headers)
        to, cc = self._recipients(args)
        count = len(to) + len(cc)
        lock = self._locks.setdefault(did, asyncio.Lock())
        async with lock:
            try:
                found = await self._conn.find_dispatch(did)
                if found.status == "sent":
                    self._log("send_tracked_mail", "already_sent", did, count)
                    return dispatch_output(found, self._mailbox)
                if found.status == "pending":
                    message_id, outcome = found.message_id, "resent_pending"
                else:
                    request = await self._draft(args, tenant, to, cc)
                    try:
                        message_id = await self._conn.create_draft(request)
                    except M365Error as exc:
                        if exc.reason not in _DRAFT_REFUSED:
                            raise
                        self._log("send_tracked_mail", "failed", did, count)
                        return {"status": "failed"}
                    outcome = "sent"
                await self._conn.send_draft(message_id)
                after = await self._conn.find_dispatch(did)
            except M365Error as exc:
                self._log("send_tracked_mail", f"error_{exc.reason}", did, count)
                raise _graph_failure(exc) from None
            except M365InputError:
                self._log("send_tracked_mail", "invalid", did, count)
                raise ToolFailure("invalid_arguments", "Mã gửi không hợp lệ.") from None
        self._log("send_tracked_mail", outcome, did, count)
        if after.status == "sent":
            return dispatch_output(after, self._mailbox)
        # Accepted by /send but not yet in Sent Items: report pending with the draft id.
        return dispatch_output(DispatchResult(status="pending", message_id=message_id,
                                              conversation_id=after.conversation_id),
                               self._mailbox)

    # ── get_mail_dispatch ────────────────────────────────────────────────────

    async def get_mail_dispatch(self, args: dict[str, Any], call: CallContext) -> dict[str, Any]:
        tenant_of(call.headers)
        did = args["dispatch_id"]
        try:
            found = await self._conn.find_dispatch(did)
        except M365Error as exc:
            self._log("get_mail_dispatch", f"error_{exc.reason}", did)
            raise _graph_failure(exc) from None
        except M365InputError:
            raise ToolFailure("invalid_arguments", "Mã gửi không hợp lệ.") from None
        self._log("get_mail_dispatch", found.status, did)
        return dispatch_output(found, self._mailbox)

    # ── list_mail_replies ────────────────────────────────────────────────────

    async def list_mail_replies(self, args: dict[str, Any], call: CallContext) -> dict[str, Any]:
        tenant_of(call.headers)
        if args["mailbox"].strip().lower() != self._mailbox.lower():
            self._log("list_mail_replies", "mailbox_not_allowed")
            raise _fail("mailbox_not_allowed", "upstream_forbidden",
                        "Chỉ đọc được hộp thư của máy chủ này.")
        since, until = _aware(args["since"], "since"), _aware(args["until"], "until")
        cid = args["conversation_id"]
        try:
            rows, cursor = await self._conn.list_conversation(
                cid, since, until, cursor=args.get("cursor"))
        except M365Error as exc:
            self._log("list_mail_replies", f"error_{exc.reason}")
            raise _graph_failure(exc) from None
        except M365InputError as exc:
            raise ToolFailure("invalid_arguments", f"Tham số không hợp lệ: {exc}") from None
        messages = []
        for row in rows:
            ext = "html" if row.body_content_type == "html" else "txt"
            key = object_key(call.headers, REPLIES_SERVER_KEY, "replies", _h(cid, 16),
                             f"{_h(row.id, 24)}.{ext}")
            await self._store.put(self._bucket, key, row.body.encode("utf-8"),
                                  "text/html; charset=utf-8" if ext == "html"
                                  else "text/plain; charset=utf-8")
            item: dict[str, Any] = {"id": row.id, "sender": row.sender or "unknown",
                                    "received_at": row.received_at or "unknown",
                                    "automatic": row.automatic,
                                    "reply_ref": f"minio://{self._bucket}/{key}"}
            if row.in_reply_to:
                item["in_reply_to"] = row.in_reply_to
            if row.references:
                item["references"] = list(row.references)
            messages.append(item)
        self._log("list_mail_replies", "ok", recipients=len(messages))
        out: dict[str, Any] = {"messages": messages}
        if cursor:
            out["cursor"] = cursor
        return out

    def handlers(self) -> dict[str, dict[str, Handler]]:
        return {"send": {"send_tracked_mail": self.send_tracked_mail},
                "dispatch": {"get_mail_dispatch": self.get_mail_dispatch},
                "replies": {"list_mail_replies": self.list_mail_replies}}


__all__ = ["MailTools", "REPLIES_SERVER_KEY", "dispatch_output"]
