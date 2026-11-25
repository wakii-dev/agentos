"""Microsoft Graph adapter of the M365 connector (spec m365-connector R-3..R-8, R-13).

A recording ``FakeTransport`` stands in for the HTTPS seam, so the tests assert the exact
wire shape (URL, params, body, headers, retry flag), the status->reason map, privacy of
error messages, dry-run behaviour of writes and the error metric. No network, no clock.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.m365_connector import (
    GraphM365Connector,
    M365Error,
    StaticTokenProvider,
    TransportResult,
)
from services.runtime.m365_connector import metrics
from services.runtime.m365_connector.models import (
    CalendarWindow,
    M365InputError,
    NewEvent,
    OutgoingMail,
)

UTC = timezone.utc
TOKEN = "TOK-SECRET-123"
BASE = "https://graph.microsoft.com/v1.0"
T0 = datetime(2026, 11, 11, 9, 0, tzinfo=UTC)
WINDOW = CalendarWindow(T0, T0 + timedelta(hours=8))
ERR_BODY = {"error": {"code": "ErrorAccessDenied",
                      "message": "alice@corp.com private subject"}}


def _run(coro):
    return asyncio.run(coro)


def _res(status=200, body=None):
    raw = body if isinstance(body, bytes) else json.dumps(body if body is not None else {}).encode()
    return TransportResult(status_code=status, body=raw)


class FakeTransport:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    async def request(self, method, url, *, headers, params=None, json=None, cap, retry):
        self.calls.append({"method": method, "url": url, "headers": dict(headers),
                           "params": params, "json": json, "cap": cap, "retry": retry})
        return self.results.pop(0)


def _make(*results, tokens=None):
    tr = FakeTransport(*results)
    conn = GraphM365Connector(transport=tr, tokens=tokens or StaticTokenProvider(TOKEN))
    return conn, tr


def _mail(**kw):
    base = {"to": ("a@x.com",), "subject": "Hi", "body": "Body"}
    base.update(kw)
    return OutgoingMail(**base)


def _event(**kw):
    base = {"subject": "Sync", "start": T0, "end": T0 + timedelta(hours=1)}
    base.update(kw)
    return NewEvent(**base)


class ExplodingTokens:
    mode = "delegated"

    async def get_token(self, scopes):
        raise AssertionError("token must not be requested")


# ── URL / path shaping ──────────────────────────────────────────────────────
def test_whoami_gets_me_with_bearer_header():
    conn, tr = _make(_res(body={"id": "1", "mail": "m@x.com"}))
    assert _run(conn.whoami()).mail == "m@x.com"
    call = tr.calls[0]
    assert (call["method"], call["url"]) == ("GET", f"{BASE}/me")
    assert call["headers"]["Authorization"] == f"Bearer {TOKEN}"
    assert call["retry"] is True


def test_whoami_with_mailbox_uses_users_path():
    conn, tr = _make(_res(body={"id": "1"}))
    _run(conn.whoami(mailbox="user@corp.com"))
    assert tr.calls[0]["url"] == f"{BASE}/users/user@corp.com"


def test_list_messages_path():
    conn, tr = _make(_res(body={"value": []}))
    _run(conn.list_messages())
    assert tr.calls[0]["url"] == f"{BASE}/me/messages"


def test_get_message_id_is_fully_url_encoded():
    conn, tr = _make(_res(body={"id": "a/b+c="}))
    _run(conn.get_message("a/b+c="))
    assert tr.calls[0]["url"] == f"{BASE}/me/messages/a%2Fb%2Bc%3D"


def test_list_events_calendar_view_params():
    conn, tr = _make(_res(body={"value": []}))
    _run(conn.list_events(WINDOW))
    call = tr.calls[0]
    assert call["url"] == f"{BASE}/me/calendarView"
    assert call["params"]["startDateTime"] == "2026-11-11T09:00:00Z"
    assert call["params"]["endDateTime"] == "2026-11-11T17:00:00Z"


def test_get_schedule_post_body_and_retry():
    conn, tr = _make(_res(body={"value": [{"scheduleId": "a@x.com",
                                           "availabilityView": "00"}]}))
    out = _run(conn.get_schedule(["a@x.com"], WINDOW))
    call = tr.calls[0]
    assert (call["method"], call["url"]) == ("POST", f"{BASE}/me/calendar/getSchedule")
    assert set(call["json"]) == {"schedules", "startTime", "endTime",
                                 "availabilityViewInterval"}
    assert call["retry"] is True
    assert out[0].schedule_id == "a@x.com"


def test_create_event_and_send_paths():
    conn, tr = _make(_res(201, {"id": "e1"}), _res(202))
    _run(conn.create_event(_event(), dry_run=False))
    _run(conn.send_message(_mail(), dry_run=False))
    assert [(c["method"], c["url"]) for c in tr.calls] == [
        ("POST", f"{BASE}/me/events"), ("POST", f"{BASE}/me/sendMail")]


# ── mailbox validation / app-only ───────────────────────────────────────────
@pytest.mark.parametrize("mailbox", ["../x", "a/b", "a?b=1", "x y"])
def test_invalid_mailbox_is_config_error_without_transport_call(mailbox):
    conn, tr = _make()
    with pytest.raises(M365Error) as ei:
        _run(conn.whoami(mailbox=mailbox))
    assert ei.value.reason == "config"
    assert tr.calls == []


def test_app_only_without_mailbox_is_config_error_without_call():
    conn, tr = _make(tokens=StaticTokenProvider("t", mode="app_only"))
    with pytest.raises(M365Error) as ei:
        _run(conn.whoami())
    assert ei.value.reason == "config"
    assert tr.calls == []


def test_app_only_with_mailbox_works():
    conn, tr = _make(_res(body={"id": "1"}), tokens=StaticTokenProvider("t", mode="app_only"))
    _run(conn.whoami(mailbox="u@corp.com"))
    assert tr.calls[0]["url"] == f"{BASE}/users/u@corp.com"


# ── list_messages params ────────────────────────────────────────────────────
@pytest.mark.parametrize("top,expected", [(0, 1), (-5, 1), (7, 7), (100, 100), (5000, 100)])
def test_list_messages_top_is_clamped(top, expected):
    conn, tr = _make(_res(body={"value": []}))
    _run(conn.list_messages(top=top))
    assert tr.calls[0]["params"]["$top"] == expected


def test_list_messages_without_filters_has_no_filter_or_orderby():
    conn, tr = _make(_res(body={"value": []}))
    _run(conn.list_messages())
    assert "$filter" not in tr.calls[0]["params"]
    assert "$orderby" not in tr.calls[0]["params"]


def test_list_messages_unread_only_filter_without_orderby():
    conn, tr = _make(_res(body={"value": []}))
    _run(conn.list_messages(unread_only=True))
    assert tr.calls[0]["params"]["$filter"] == "isRead eq false"
    assert "$orderby" not in tr.calls[0]["params"]


def test_list_messages_since_and_unread_filter_with_orderby():
    conn, tr = _make(_res(body={"value": []}))
    _run(conn.list_messages(unread_only=True, since=T0))
    p = tr.calls[0]["params"]
    assert p["$filter"] == "receivedDateTime ge 2026-11-11T09:00:00Z and isRead eq false"
    assert p["$orderby"] == "receivedDateTime desc"


def test_list_messages_naive_since_rejected_before_call():
    conn, tr = _make()
    with pytest.raises(M365InputError):
        _run(conn.list_messages(since=datetime(2026, 1, 1)))
    assert tr.calls == []


# ── status map + privacy ────────────────────────────────────────────────────
STATUS_REASON = [(401, "auth"), (403, "consent"), (404, "not_found"), (429, "throttled"),
                 (500, "transient"), (503, "transient"), (400, "payload"), (302, "config")]


def _failing_whoami(status):
    conn, _ = _make(_res(status, ERR_BODY))
    with pytest.raises(M365Error) as ei:
        _run(conn.whoami())
    return ei.value


@pytest.mark.parametrize("status,reason", STATUS_REASON)
def test_status_maps_to_reason(status, reason):
    err = _failing_whoami(status)
    assert (err.reason, err.status) == (reason, status)
    assert err.retryable is (reason in ("throttled", "transient"))


def test_403_message_names_scopes_and_sets_hint():
    err = _failing_whoami(403)
    assert err.scopes_hint == ("User.Read",)
    assert "User.Read" in str(err)


def test_403_on_list_messages_hint_names_mail_scopes():
    conn, _ = _make(_res(403, ERR_BODY))
    with pytest.raises(M365Error) as ei:
        _run(conn.list_messages())
    assert "Mail.Read" in str(ei.value) and "Mail.ReadBasic" in ei.value.scopes_hint


@pytest.mark.parametrize("status,_reason", STATUS_REASON)
def test_error_messages_never_leak_pii_or_token(status, _reason):
    err = _failing_whoami(status)
    text = str(err)
    for secret in ("alice", "private subject", TOKEN):
        assert secret not in text
    if status != 302:
        assert err.code == "ErrorAccessDenied"
        assert "ErrorAccessDenied" in text


def test_unexpected_2xx_is_payload_error():
    conn, _ = _make(_res(204, b""))
    with pytest.raises(M365Error) as ei:
        _run(conn.whoami())
    assert ei.value.reason == "payload"


def test_static_token_provider_repr_hides_token():
    p = StaticTokenProvider(TOKEN)
    assert TOKEN not in repr(p) and TOKEN not in str(p)


# ── writes: send ────────────────────────────────────────────────────────────
def test_send_dry_run_default_no_call_and_no_token_request():
    tr = FakeTransport()
    conn = GraphM365Connector(transport=tr, tokens=ExplodingTokens())
    r = _run(conn.send_message(_mail(to=("a@x.com", "b@x.com"))))
    assert (r.status, r.dry_run, r.recipients) == ("dry_run", True, 2)
    assert tr.calls == []


def test_send_real_accepted_payload_and_no_retry():
    conn, tr = _make(_res(202, b""))
    r = _run(conn.send_message(_mail(), dry_run=False))
    assert (r.status, r.dry_run, r.recipients) == ("accepted", False, 1)
    call = tr.calls[0]
    assert call["retry"] is False
    body = call["json"]
    assert body["saveToSentItems"] is True
    assert body["message"]["subject"] == "Hi"
    assert body["message"]["body"] == {"contentType": "Text", "content": "Body"}
    assert body["message"]["toRecipients"] == [{"emailAddress": {"address": "a@x.com"}}]
    assert "ccRecipients" not in body["message"] and "bccRecipients" not in body["message"]


def test_send_html_cc_bcc_and_save_flag():
    conn, tr = _make(_res(202, b""))
    mail = _mail(cc=("c@x.com",), bcc=("d@x.com",), content_type="html",
                 save_to_sent_items=False)
    _run(conn.send_message(mail, dry_run=False))
    body = tr.calls[0]["json"]
    assert body["message"]["body"]["contentType"] == "HTML"
    assert body["message"]["ccRecipients"] == [{"emailAddress": {"address": "c@x.com"}}]
    assert body["message"]["bccRecipients"] == [{"emailAddress": {"address": "d@x.com"}}]
    assert body["saveToSentItems"] is False


def test_send_answered_200_is_payload_error():
    conn, _ = _make(_res(200, {}))
    with pytest.raises(M365Error) as ei:
        _run(conn.send_message(_mail(), dry_run=False))
    assert ei.value.reason == "payload"


def test_send_403_is_consent_with_mail_send_hint():
    conn, _ = _make(_res(403, ERR_BODY))
    with pytest.raises(M365Error) as ei:
        _run(conn.send_message(_mail(), dry_run=False))
    assert ei.value.reason == "consent" and "Mail.Send" in ei.value.scopes_hint


# ── writes: create_event ────────────────────────────────────────────────────
def test_create_event_dry_run_no_call():
    tr = FakeTransport()
    conn = GraphM365Connector(transport=tr, tokens=ExplodingTokens())
    r = _run(conn.create_event(_event(attendees=("a@x.com",))))
    assert (r.status, r.dry_run, r.invitations, r.attendees) == ("dry_run", True, True, 1)
    assert _run(conn.create_event(_event())).invitations is False
    assert tr.calls == []


def test_create_event_real_without_transaction_id_does_not_retry():
    conn, tr = _make(_res(201, {"id": "evt-9"}))
    r = _run(conn.create_event(_event(attendees=("a@x.com",)), dry_run=False))
    assert (r.status, r.event_id, r.invitations) == ("created", "evt-9", True)
    call = tr.calls[0]
    assert call["retry"] is False
    assert "transactionId" not in call["json"]
    assert call["json"]["attendees"] == [
        {"emailAddress": {"address": "a@x.com"}, "type": "required"}]
    assert call["json"]["start"] == {"dateTime": "2026-11-11T09:00:00", "timeZone": "UTC"}


def test_create_event_with_transaction_id_retries():
    conn, tr = _make(_res(201, {"id": "e"}))
    _run(conn.create_event(_event(transaction_id="tx-1"), dry_run=False))
    assert tr.calls[0]["retry"] is True
    assert tr.calls[0]["json"]["transactionId"] == "tx-1"


def test_create_event_non_201_is_payload_error():
    conn, _ = _make(_res(200, {"id": "e"}))
    with pytest.raises(M365Error) as ei:
        _run(conn.create_event(_event(), dry_run=False))
    assert ei.value.reason == "payload"


# ── get_schedule input ──────────────────────────────────────────────────────
def test_get_schedule_dedupes_request_addresses():
    conn, tr = _make(_res(body={"value": []}))
    _run(conn.get_schedule(["A@x.com", "a@x.com", "b@x.com"], WINDOW))
    assert tr.calls[0]["json"]["schedules"] == ["A@x.com", "b@x.com"]


@pytest.mark.parametrize("emails", [[], [f"u{i}@x.com" for i in range(21)]])
def test_get_schedule_invalid_list_rejected_before_call(emails):
    conn, tr = _make()
    with pytest.raises(M365InputError):
        _run(conn.get_schedule(emails, WINDOW))
    assert tr.calls == []


# ── JSON failures ───────────────────────────────────────────────────────────
@pytest.mark.parametrize("body", [b"not json", b"[1, 2]"])
def test_non_object_json_is_payload_error(body):
    conn, _ = _make(_res(200, body))
    with pytest.raises(M365Error) as ei:
        _run(conn.whoami())
    assert ei.value.reason == "payload"


def test_list_without_value_array_is_payload_error():
    conn, _ = _make(_res(200, {"foo": 1}))
    with pytest.raises(M365Error) as ei:
        _run(conn.list_messages())
    assert ei.value.reason == "payload"


# ── constructor guards ──────────────────────────────────────────────────────
def test_constructor_rejects_transport_without_request():
    with pytest.raises(M365Error) as ei:
        GraphM365Connector(transport=object(), tokens=StaticTokenProvider("t"))
    assert ei.value.reason == "config"


@pytest.mark.parametrize("tokens", [object(), type("NoMode", (), {"get_token": lambda s, x: 1})()])
def test_constructor_rejects_bad_token_provider(tokens):
    with pytest.raises(M365Error) as ei:
        GraphM365Connector(transport=FakeTransport(), tokens=tokens)
    assert ei.value.reason == "config"


# ── metrics (R-13) ──────────────────────────────────────────────────────────
def test_consent_error_increments_error_counter_with_fixed_labels():
    counter = metrics.M365_CALL_ERRORS
    child = getattr(counter.labels(adapter="graph", op="whoami", reason="consent"),
                    "_value", None)
    if child is None or not hasattr(child, "get"):
        pytest.skip("prometheus_client not available")
    before = child.get()
    _failing_whoami(403)
    assert child.get() == before + 1
