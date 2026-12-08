"""Mail-dispatch ops of the M365 connector (spec mail-worker R-5, R-13, R-16, T-2).

A recording ``FakeTransport`` stands in for the HTTPS seam (no network): draft wire
shape, send-without-retry, the dispatch outcomes, conversation paging + header parsing,
the rotating refresh-token provider and mock-adapter parity.
"""
from __future__ import annotations

import asyncio
import base64
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs

import pytest

from services.runtime.m365_connector import (
    GraphM365Connector,
    M365Error,
    MockM365Connector,
    StaticTokenProvider,
    TransportResult,
)
from services.runtime.m365_connector.graph_paths import (
    DISPATCH_PROPERTY_ID,
    dispatch_filter,
    odata_quote,
)
from services.runtime.m365_connector.models import (
    DispatchResult,
    DraftAttachment,
    DraftRequest,
    M365InputError,
    ReplyMessage,
)
from services.runtime.m365_connector.token_provider import RefreshTokenProvider

UTC = timezone.utc
BASE = "https://graph.microsoft.com/v1.0"
T0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
T1 = T0 + timedelta(days=7)


def _run(coro):
    return asyncio.run(coro)


def _res(status=200, body=None):
    raw = body if isinstance(body, bytes) else json.dumps(body if body is not None else {}).encode()
    return TransportResult(status_code=status, body=raw)


class FakeTransport:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    async def request(self, method, url, *, headers, params=None, json=None, cap, retry,
                      data=None):
        self.calls.append({"method": method, "url": url, "headers": dict(headers),
                           "params": params, "json": json, "retry": retry, "data": data})
        return self.results.pop(0)


def _make(*results):
    tr = FakeTransport(*results)
    return GraphM365Connector(transport=tr, tokens=StaticTokenProvider("TOK")), tr


def _draft(**kw):
    base = dict(dispatch_id="d-1", to=("a@corp.com",), subject="Xin duyệt", body="<p>x</p>")
    base.update(kw)
    return DraftRequest(**base)


# ── models ─────────────────────────────────────────────────────────────────


def test_draft_request_validates():
    with pytest.raises(M365InputError):
        _draft(dispatch_id="")
    with pytest.raises(M365InputError):
        _draft(to=())
    with pytest.raises(M365InputError):
        _draft(attachments=(("../x.csv", "text/csv", b"a"),))
    with pytest.raises(M365InputError):
        _draft(attachments=(("big.bin", "application/octet-stream", b"0" * (3 * 1024 * 1024 + 1)),))
    req = _draft(attachments=(("a.csv", "text/csv", b"1,2"),))
    assert isinstance(req.attachments[0], DraftAttachment)
    assert "1,2" not in repr(req.attachments[0])


def test_dispatch_result_status_enum():
    with pytest.raises(M365InputError):
        DispatchResult(status="delivered")
    assert DispatchResult(status="not_found").to_dict() == {"status": "not_found"}


def test_odata_quote_escapes_single_quotes():
    assert odata_quote("o'neil") == "'o''neil'"
    assert "'x''y'" in dispatch_filter("x'y")


# ── create_draft / send_draft ──────────────────────────────────────────────


def test_create_draft_body_shape():
    conn, tr = _make(_res(201, {"id": "M1"}))
    req = _draft(cc=("c@corp.com",), attachments=(("a.csv", "text/csv", b"1,2"),))
    assert _run(conn.create_draft(req)) == "M1"
    call = tr.calls[0]
    assert call["method"] == "POST" and call["url"] == f"{BASE}/me/messages"
    assert call["retry"] is False
    body = call["json"]
    assert body["body"] == {"contentType": "HTML", "content": "<p>x</p>"}
    assert body["toRecipients"] == [{"emailAddress": {"address": "a@corp.com"}}]
    assert body["ccRecipients"] == [{"emailAddress": {"address": "c@corp.com"}}]
    assert body["singleValueExtendedProperties"] == [
        {"id": DISPATCH_PROPERTY_ID, "value": "d-1"}]
    att = body["attachments"][0]
    assert att["@odata.type"] == "#microsoft.graph.fileAttachment"
    assert att["name"] == "a.csv" and att["contentType"] == "text/csv"
    assert base64.b64decode(att["contentBytes"]) == b"1,2"


def test_create_draft_without_id_is_payload_error():
    conn, _ = _make(_res(201, {}))
    with pytest.raises(M365Error) as ei:
        _run(conn.create_draft(_draft()))
    assert ei.value.reason == "payload"


def test_send_draft_expects_202_and_never_retries():
    conn, tr = _make(_res(202, b""))
    assert _run(conn.send_draft("A/B=")) is None
    assert tr.calls[0]["url"] == f"{BASE}/me/messages/A%2FB%3D/send"
    assert tr.calls[0]["retry"] is False


def test_send_draft_5xx_raises_once():
    conn, tr = _make(_res(503, {}), _res(202, b""))
    with pytest.raises(M365Error) as ei:
        _run(conn.send_draft("M1"))
    assert ei.value.reason == "transient"
    assert len(tr.calls) == 1


def test_send_draft_200_is_unexpected():
    conn, _ = _make(_res(200, {}))
    with pytest.raises(M365Error):
        _run(conn.send_draft("M1"))


# ── find_dispatch ──────────────────────────────────────────────────────────


def test_find_dispatch_sent():
    conn, tr = _make(_res(200, {"value": [{
        "id": "S1", "conversationId": "C1", "internetMessageId": "<i@x>",
        "sentDateTime": "2026-12-01T01:00:00Z"}]}))
    r = _run(conn.find_dispatch("d-1", mailbox="ops@corp.com"))
    assert r == DispatchResult("sent", "S1", "C1", "<i@x>", "2026-12-01T01:00:00Z")
    assert len(tr.calls) == 1
    assert tr.calls[0]["url"] == f"{BASE}/users/ops@corp.com/mailFolders/sentitems/messages"
    assert tr.calls[0]["params"]["$filter"] == dispatch_filter("d-1")


def test_find_dispatch_pending():
    conn, tr = _make(_res(200, {"value": []}), _res(200, {"value": [
        {"id": "D1", "conversationId": "C1"}]}))
    r = _run(conn.find_dispatch("d-1"))
    assert (r.status, r.message_id, r.conversation_id) == ("pending", "D1", "C1")
    assert tr.calls[1]["url"].endswith("/mailFolders/drafts/messages")


def test_find_dispatch_not_found():
    conn, _ = _make(_res(200, {"value": []}), _res(200, {"value": []}))
    assert _run(conn.find_dispatch("d-1")).status == "not_found"


def test_find_dispatch_error_is_not_masked_as_not_found():
    conn, _ = _make(_res(403, {"error": {"code": "ErrorAccessDenied"}}))
    with pytest.raises(M365Error) as ei:
        _run(conn.find_dispatch("d-1"))
    assert ei.value.reason == "consent" and ei.value.scopes_hint == ("Mail.ReadWrite",)


# ── list_conversation ──────────────────────────────────────────────────────


def _reply(mid, headers, unique="ok"):
    return {"id": mid, "from": {"emailAddress": {"address": "b@corp.com"}},
            "receivedDateTime": "2026-12-02T03:00:00Z", "internetMessageId": f"<{mid}@x>",
            "uniqueBody": {"contentType": "text", "content": unique},
            "internetMessageHeaders": headers}


def test_list_conversation_pagination_and_headers():
    next_link = f"{BASE}/me/messages?$skiptoken=abc"
    conn, tr = _make(
        _res(200, {"value": [_reply("R1", [
            {"name": "In-Reply-To", "value": "<orig@x>"},
            {"name": "References", "value": "<a@x> <orig@x>"}])],
            "@odata.nextLink": next_link}),
        _res(200, {"value": [_reply("R2", [
            {"name": "Auto-Submitted", "value": "auto-replied"}], unique="OOO")]}))
    rows, cur = _run(conn.list_conversation("C'1", T0, T1))
    assert cur == next_link
    first = tr.calls[0]["params"]
    assert first["$filter"] == ("conversationId eq 'C''1' and receivedDateTime ge "
                                "2026-12-01T00:00:00Z and receivedDateTime lt "
                                "2026-12-08T00:00:00Z")
    assert "uniqueBody" in first["$select"] and "internetMessageHeaders" in first["$select"]
    r1 = rows[0]
    assert (r1.id, r1.sender, r1.in_reply_to) == ("R1", "b@corp.com", "<orig@x>")
    assert r1.references == ("<a@x>", "<orig@x>") and r1.automatic is False
    assert r1.body == "ok"
    rows2, cur2 = _run(conn.list_conversation("C'1", T0, T1, cursor=cur))
    assert tr.calls[1]["url"] == next_link and tr.calls[1]["params"] is None
    assert cur2 is None and rows2[0].automatic is True and rows2[0].body == "OOO"


def test_list_conversation_rejects_foreign_cursor():
    conn, tr = _make()
    with pytest.raises(M365InputError):
        _run(conn.list_conversation("C1", T0, T1, cursor="https://evil.example.com/v1.0/x"))
    assert tr.calls == []


def test_list_conversation_requires_aware_window():
    conn, _ = _make()
    with pytest.raises(M365InputError):
        _run(conn.list_conversation("C1", T0.replace(tzinfo=None), T1))
    with pytest.raises(M365InputError):
        _run(conn.list_conversation("C1", T1, T0))


def test_reply_auto_detection_variants():
    assert ReplyMessage.from_graph(_reply("x", [
        {"name": "Auto-Submitted", "value": "no"}])).automatic is False
    assert ReplyMessage.from_graph(_reply("x", [
        {"name": "Precedence", "value": "bulk"}])).automatic is True
    assert ReplyMessage.from_graph(_reply("x", None)).in_reply_to == ""


# ── RefreshTokenProvider ───────────────────────────────────────────────────


def _tok(access, refresh, expires=3600):
    return _res(200, {"access_token": access, "refresh_token": refresh,
                      "expires_in": expires, "token_type": "Bearer"})


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _provider(tr, persist, clock=None):
    return RefreshTokenProvider(
        transport=tr, tenant="tenant-x", client_id="cid", client_secret="CSECRET",
        refresh_token="RT0", persist=persist, clock=clock or Clock())


def test_refresh_rotates_and_caches():
    saved = []
    clock = Clock()
    tr = FakeTransport(_tok("AT1", "RT1"), _tok("AT2", "RT2"))
    p = _provider(tr, saved.append, clock)
    assert _run(p.get_token(["Mail.Send"])) == "AT1"
    assert _run(p.get_token(["Mail.Send"])) == "AT1"  # cached
    assert len(tr.calls) == 1
    clock.t += 3600 - 299  # inside the refresh skew
    assert _run(p.get_token(["Mail.Send"])) == "AT2"
    assert saved == ["RT1", "RT2"]
    forms = [parse_qs(c["data"]) for c in tr.calls]
    assert forms[0]["refresh_token"] == ["RT0"] and forms[1]["refresh_token"] == ["RT1"]
    assert forms[0]["grant_type"] == ["refresh_token"]
    assert "offline_access" in forms[0]["scope"][0]
    assert tr.calls[0]["url"] == ("https://login.microsoftonline.com/tenant-x"
                                  "/oauth2/v2.0/token")
    assert tr.calls[0]["retry"] is False


def test_refresh_async_persist_is_awaited():
    saved = []

    async def persist(tok):
        saved.append(tok)

    p = _provider(FakeTransport(_tok("AT1", "RT1")), persist)
    assert _run(p.get_token([])) == "AT1" and saved == ["RT1"]


def test_persist_failure_raises_and_stops():
    def persist(tok):
        raise OSError(f"disk full writing {tok}")

    tr = FakeTransport(_tok("AT1", "RT1"), _tok("AT2", "RT2"))
    p = _provider(tr, persist)
    with pytest.raises(M365Error) as ei:
        _run(p.get_token([]))
    assert ei.value.reason == "config"
    assert "RT1" not in str(ei.value) and "AT1" not in str(ei.value)
    assert ei.value.__cause__ is None
    with pytest.raises(M365Error):
        _run(p.get_token([]))
    assert len(tr.calls) == 1  # never refreshed again, never used AT1


def test_refresh_rejected_is_auth_and_leaks_nothing():
    tr = FakeTransport(_res(400, {"error": "invalid_grant",
                                  "error_description": "RT0 expired"}))
    p = _provider(tr, lambda t: None)
    with pytest.raises(M365Error) as ei:
        _run(p.get_token([]))
    assert ei.value.reason == "auth" and ei.value.code == "invalid_grant"
    assert "RT0" not in str(ei.value) and "CSECRET" not in str(ei.value)


def test_refresh_provider_repr_has_no_secrets():
    p = _provider(FakeTransport(_tok("AT1", "RT1")), lambda t: None)
    _run(p.get_token([]))
    text = repr(p) + str(p)
    for secret in ("RT0", "RT1", "AT1", "CSECRET"):
        assert secret not in text


def test_refresh_provider_drives_graph_adapter():
    tr = FakeTransport(_tok("AT1", "RT1"), _res(202, b""))
    p = _provider(tr, lambda t: None)
    conn = GraphM365Connector(transport=tr, tokens=p)
    _run(conn.send_draft("M1"))
    assert tr.calls[1]["headers"]["Authorization"] == "Bearer AT1"


# ── mock adapter parity ────────────────────────────────────────────────────


def test_mock_dispatch_lifecycle():
    conn = MockM365Connector()
    assert _run(conn.find_dispatch("d-1")).status == "not_found"
    mid = _run(conn.create_draft(_draft()))
    pending = _run(conn.find_dispatch("d-1"))
    assert pending.status == "pending" and pending.message_id == mid
    _run(conn.send_draft(mid))
    sent = _run(conn.find_dispatch("d-1"))
    assert sent.status == "sent" and sent.conversation_id and sent.internet_message_id
    with pytest.raises(M365Error):
        _run(conn.send_draft(mid))  # second send refused


def test_mock_list_conversation_pages():
    conn = MockM365Connector()
    _run(conn.send_draft(_run(conn.create_draft(_draft()))))
    cid = _run(conn.find_dispatch("d-1")).conversation_id
    for i in range(3):
        conn.add_sandbox_reply(cid, ReplyMessage(
            id=f"r{i}", sender="b@corp.com", received_at=f"2026-12-0{i + 2}T00:00:00Z"))
    rows, cur = _run(conn.list_conversation(cid, T0, T1))
    assert [r.id for r in rows] == ["r0", "r1"] and cur
    rows2, cur2 = _run(conn.list_conversation(cid, T0, T1, cursor=cur))
    assert [r.id for r in rows2] == ["r2"] and cur2 is None


def test_dispatch_reads_use_the_consented_read_write_scope():
    """The mail app is consented for Mail.ReadWrite + Mail.Send; Entra refuses a Mail.Read
    request (AADSTS65001), so no dispatch operation may ask for a scope outside that set."""
    from services.runtime.m365_connector.graph_mail_dispatch import DISPATCH_SCOPES
    assert DISPATCH_SCOPES["find_dispatch"] == ("Mail.ReadWrite",)
    assert DISPATCH_SCOPES["list_conversation"] == ("Mail.ReadWrite",)
    used = {s for scopes in DISPATCH_SCOPES.values() for s in scopes}
    assert used <= {"Mail.ReadWrite", "Mail.Send"}
