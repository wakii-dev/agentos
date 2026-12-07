from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from services.runtime.activities import mail_flows
from tools.mcp_mock import load_fixture

SENT = datetime(2026, 12, 1, tzinfo=timezone.utc)
EXPIRES = datetime(2026, 12, 4, tzinfo=timezone.utc)
ROW = {
    "mailbox": "mailbox-a",
    "conversation_id": "thread",
    "internet_message_id": "<original-a@example.invalid>",
    "recipients": ["to@example.invalid"],
    "sent_at": SENT,
    "expires_at": EXPIRES,
}
REPLY = {
    "id": "reply-a",
    "sender": "To@example.invalid",
    "received_at": EXPIRES.isoformat(),
    "in_reply_to": ROW["internet_message_id"],
    "reply_ref": "fixture/reply-a",
}


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, True),
        ({"in_reply_to": "<original-b@example.invalid>"}, False),
        ({"sender": "cc@example.invalid"}, False),
        ({"received_at": "2026-12-04T00:00:01+00:00"}, False),
        ({"automatic": True}, False),
        ({"in_reply_to": None}, False),
        ({"in_reply_to": None, "references": [ROW["internet_message_id"], "<b@example.invalid>"]},
         False),
    ],
)
def test_reply_must_address_the_original_mail(overrides, expected):
    assert mail_flows._match({**REPLY, **overrides}, ROW) is expected


@pytest.mark.asyncio
async def test_tracker_scans_all_pages_and_returns_first_matching_reply(monkeypatch):
    earlier = {**REPLY, "id": "reply-earlier", "received_at": "2026-12-02T00:00:00+00:00"}
    tool = AsyncMock(side_effect=[
        {"messages": [REPLY], "cursor": "second"},
        {"messages": [earlier]},
    ])
    monkeypatch.setattr(mail_flows, "_tool", tool)
    assert await mail_flows._find_reply({}, "test", ROW) == earlier
    assert tool.await_args_list[1].args[-1]["cursor"] == "second"


@pytest.mark.asyncio
async def test_incomplete_scan_cannot_return_timeout(monkeypatch):
    tool = AsyncMock(side_effect=[{"messages": [], "cursor": "page"}, TimeoutError()])
    monkeypatch.setattr(mail_flows, "_tool", tool)
    with pytest.raises(TimeoutError):
        await mail_flows._find_reply({}, "test", ROW)


SENT_META = {"status": "sent", "message_id": "m", "sent_at": SENT.isoformat(),
             "mailbox": "mb", "conversation_id": "c", "internet_message_id": "<i@example.invalid>"}


@pytest.mark.parametrize("wait", [False, True])
def test_sent_dispatch_with_all_fields_passes(wait):
    mail_flows._check_sent({"wait_for_reply": wait}, SENT_META)


@pytest.mark.parametrize(("wait", "drop"), [(False, "sent_at"), (False, "message_id"),
                                            (True, "conversation_id"), (True, "mailbox")])
def test_sent_dispatch_missing_field_fails_loud_without_retry(wait, drop):
    meta = {k: v for k, v in SENT_META.items() if k != drop}
    with pytest.raises(mail_flows.ApplicationError) as err:
        mail_flows._check_sent({"wait_for_reply": wait}, meta)
    assert err.value.non_retryable and drop in str(err.value)


def test_sent_dispatch_naive_timestamp_fails_loud():
    with pytest.raises(mail_flows.ApplicationError) as err:
        mail_flows._check_sent({}, {**SENT_META, "sent_at": "2026-12-01T00:00:00"})
    assert err.value.non_retryable


def test_tool_uses_run_step_key_for_the_write_only():
    calls = []

    async def fake(ctx, **kw):
        calls.append(kw["idempotency"])
        return {}

    import asyncio
    orig = mail_flows.mcp_call
    mail_flows.mcp_call = fake
    try:
        asyncio.run(mail_flows._tool({}, "t", "send_tracked_mail", {}, write=True))
        asyncio.run(mail_flows._tool({}, "t", "get_mail_dispatch", {}))
    finally:
        mail_flows.mcp_call = orig
    assert calls == ["run_step", "none"]


def test_mail_tables_have_tenant_rls():
    from services.runtime.migrations.mail_flows import DDL
    joined = "\n".join(DDL)
    for table in ("mail_sends", "mail_pending"):
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in joined


def test_mock_dispatch_and_tracking_tools_are_registered():
    names = {tool["name"] for tool in load_fixture("mail")["tools"]}
    assert {"send_tracked_mail", "get_mail_dispatch"} <= names
    assert "list_mail_replies" not in names
    assert [tool["name"] for tool in load_fixture("mail-replies")["tools"]] == ["list_mail_replies"]
