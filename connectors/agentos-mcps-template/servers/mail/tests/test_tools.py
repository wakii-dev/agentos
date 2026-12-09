"""Behaviour of the mail server (spec mail-worker R-5, R-6, R-7, R-15, R-16, R-17) against
the m365_connector mock adapter / a fake Graph Transport and an in-memory store."""
from __future__ import annotations

import json
import logging

import mcp_conformance as checker
import pytest
import server as mail
from agentos_mcp_sdk.refs import TENANT_ARG
from agentos_mcp_sdk.server import BearerKeyError
from fake_mail import (
    BODY_TEXT,
    BUCKET,
    KEYS,
    MAILBOX,
    OTHER_TENANT,
    TENANT,
    CountingMock,
    MemoryStore,
    send_args,
    with_tenant,
    write_files,
)
from m365_connector.models import DraftRequest, ReplyMessage


@pytest.fixture
def conn() -> CountingMock:
    return CountingMock()


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()


@pytest.fixture
def url(serve, tmp_path, conn, store):
    app = mail.create_app(mock=False, mailbox=MAILBOX, connector=conn, store=store,
                          store_bucket=BUCKET, **write_files(tmp_path))
    return serve(with_tenant(app))


def _client(url, route, key=None):
    return checker.Client(f"{url}/mcp/{route}", KEYS[route] if key is None else key, 10)


def _call(url, route, name, args):
    _, resp = _client(url, route).rpc("tools/call", {"name": name, "arguments": args})
    return resp["result"]


def _ok(result):
    assert result["isError"] is False, result
    return result["structuredContent"]


def _err(result):
    assert result["isError"] is True, result
    return result["_meta"]["io.agentos/error"]["code"], result["content"][0]["text"]


def test_mail_accepts_the_tenant_argument_without_a_header(serve, tmp_path, conn, store):
    app = mail.create_app(mock=False, mailbox=MAILBOX, connector=conn, store=store,
                          store_bucket=BUCKET, **write_files(tmp_path))
    url = serve(app)
    arguments = send_args(dispatch_id="tenant-arg")
    result = _call(url, "send", "send_tracked_mail", {**arguments, TENANT_ARG: TENANT})

    assert _ok(result)["status"] == "sent"
    assert conn.sent == 1


# ── bearer per route (R-6) ───────────────────────────────────────────────────


@pytest.mark.parametrize("route", ["send", "dispatch", "replies"])
def test_each_route_refuses_no_key_wrong_key_and_other_routes_keys(url, route):
    for key in [None, "wrong-key", *[k for r, k in KEYS.items() if r != route]]:
        ans, _ = _client(url, route).rpc("tools/list", {}, token=key)
        assert ans.status == 401, (route, key)
    ans, resp = _client(url, route).rpc("tools/list", {})
    assert ans.status == 200
    assert len(resp["result"]["tools"]) == 1


def test_unknown_route_is_404_and_health_metrics_are_open(url):
    import urllib.request

    for path in ("/healthz", "/metrics"):
        with urllib.request.urlopen(url + path, timeout=5) as resp:  # noqa: S310 - 127.0.0.1
            assert resp.status == 200
    ans, _ = checker.Client(f"{url}/mcp/other", KEYS["send"], 5).rpc("tools/list", {})
    assert ans.status == 404


def test_missing_or_empty_key_file_refuses_to_start(tmp_path):
    files = write_files(tmp_path)
    keys = {k: v for k, v in files.items() if k.endswith("_key_file")}
    with pytest.raises(SystemExit):
        mail.create_app(mock=True, **{**keys, "replies_key_file": None})
    (tmp_path / "empty.key").write_text("", encoding="utf-8")
    with pytest.raises(BearerKeyError):
        mail.create_app(mock=True, **{**keys, "send_key_file": str(tmp_path / "empty.key")})


# ── recipient / CC / mailbox / tenant limits (R-7) ───────────────────────────


def test_recipient_outside_domains_is_refused_before_any_graph_call(url, conn):
    code, text = _err(_call(url, "send", "send_tracked_mail",
                            send_args(to=["someone@elsewhere.invalid"])))
    assert code == "upstream_forbidden" and text.startswith("[recipient_not_allowed]")
    assert conn.created == conn.sent == 0


def test_cc_from_the_use_case_reaches_the_draft(url, conn):
    _ok(_call(url, "send", "send_tracked_mail",
              send_args(cc=["CC.One@Example.com", "to.one@example.com"])))
    (request,) = conn.requests
    assert request.to == ("to.one@example.com",)
    assert [a.lower() for a in request.cc] == ["cc.one@example.com"]

def test_cc_outside_the_domain_is_refused_before_any_graph_call(url, conn):
    code, text = _err(_call(url, "send", "send_tracked_mail",
                            send_args(cc=["someone@elsewhere.invalid"])))
    assert code == "upstream_forbidden" and text.startswith("[recipient_not_allowed]")
    assert conn.created == conn.sent == 0

@pytest.fixture
def fpt_url(serve, tmp_path, conn, store):
    files = {**write_files(tmp_path), "allowed_domains": ["fpt.com"]}
    app = mail.create_app(mock=False, mailbox=MAILBOX, connector=conn, store=store,
                          store_bucket=BUCKET, **files)
    return serve(with_tenant(app))

@pytest.mark.parametrize("field", ["to", "cc"])
@pytest.mark.parametrize("address", ["x@sub.fpt.com", "x@fpt.com.vn", "x@other.com"])
def test_only_the_exact_configured_domain_is_allowed(fpt_url, conn, field, address):
    args = send_args(**{"to": ["x@FPT.com"], "cc": [], field: [address]})
    code, text = _err(_call(fpt_url, "send", "send_tracked_mail", args))
    assert code == "upstream_forbidden" and text.startswith("[recipient_not_allowed]")
    assert conn.created == conn.sent == 0

def test_configured_domain_is_case_insensitive(fpt_url, conn):
    _ok(_call(fpt_url, "send", "send_tracked_mail", send_args(to=["x@FPT.com"],
                                                                cc=["y@fpt.COM"])))
    assert conn.created == 1

def test_missing_allowed_domain_refuses_to_start(tmp_path, conn, store):
    from mail_config import AllowedDomainError

    for domains in (None, [], ["not a domain"]):
        files = {**write_files(tmp_path), "allowed_domains": domains}
        with pytest.raises(AllowedDomainError):
            mail.create_app(mock=False, mailbox=MAILBOX, connector=conn, store=store,
                            store_bucket=BUCKET, **files)

def test_ref_outside_the_calling_tenant_is_refused(url, conn):
    bad = f"minio://{BUCKET}/tenants/{OTHER_TENANT}/runs/r1/body.html"
    for args in (send_args(body_ref=bad), send_args(attachments=[bad]),
                 send_args(body_ref=f"minio://other-bucket/tenants/{TENANT}/x/b.html")):
        code, text = _err(_call(url, "send", "send_tracked_mail", args))
        assert code == "upstream_forbidden" and text.startswith("[ref_not_allowed]")
    assert conn.created == 0


def test_no_tenant_header_fails_closed(serve, tmp_path, conn, store):
    app = mail.create_app(mock=False, mailbox=MAILBOX, connector=conn, store=store,
                          store_bucket=BUCKET, **write_files(tmp_path))
    code, _ = _err(_call(serve(app), "send", "send_tracked_mail", send_args()))
    assert code == "invalid_arguments" and conn.created == 0


def test_mailbox_not_allowed(url):
    code, text = _err(_call(url, "replies", "list_mail_replies", {
        "mailbox": "other@example.com", "conversation_id": "c",
        "since": "2026-12-01T00:00:00Z", "until": "2026-12-02T00:00:00Z"}))
    assert code == "upstream_forbidden" and text.startswith("[mailbox_not_allowed]")


# ── exactly once (R-16) ──────────────────────────────────────────────────────


def test_same_dispatch_id_twice_sends_once(url, conn):
    first = _ok(_call(url, "send", "send_tracked_mail", send_args()))
    second = _ok(_call(url, "send", "send_tracked_mail", send_args()))
    assert first["status"] == second["status"] == "sent"
    assert first["message_id"] == second["message_id"] and first["mailbox"] == MAILBOX
    assert conn.created == 1 and conn.sent == 1


async def _pending_draft(conn: CountingMock) -> str:
    return await conn.create_draft(DraftRequest(
        dispatch_id="d-0001", to=("to.one@example.com",), subject="s", body="b"))


def test_pending_draft_is_sent_not_recreated(url, conn):
    import asyncio

    draft_id = asyncio.run(_pending_draft(conn))
    out = _ok(_call(url, "send", "send_tracked_mail", send_args()))
    assert out["status"] == "sent" and out["message_id"] == draft_id
    assert conn.created == 1 and conn.sent == 1


def test_get_mail_dispatch_not_found_pending_sent(url, conn):
    import asyncio

    get = lambda: _ok(_call(url, "dispatch", "get_mail_dispatch",  # noqa: E731
                            {"dispatch_id": "d-0001"}))
    assert get() == {"status": "not_found"}
    asyncio.run(_pending_draft(conn))
    assert get()["status"] == "pending"
    _ok(_call(url, "send", "send_tracked_mail", send_args()))
    out = get()
    assert out["status"] == "sent" and out["internet_message_id"] and out["sent_at"]


# ── replies → refs, no mail text in the result (R-3) ─────────────────────────


def test_replies_are_stored_under_the_tenant_and_returned_as_refs(url, conn, store):
    sent = _ok(_call(url, "send", "send_tracked_mail", send_args()))
    conn.add_sandbox_reply(sent["conversation_id"], ReplyMessage(
        id="r1", sender="to.one@example.com", received_at="2026-12-01T10:00:00Z",
        in_reply_to=sent["internet_message_id"], references=(sent["internet_message_id"],),
        body="approve REPLY-MARKER", body_content_type="text"))
    out = _ok(_call(url, "replies", "list_mail_replies", {
        "mailbox": MAILBOX, "conversation_id": sent["conversation_id"],
        "since": "2026-12-01T00:00:00Z", "until": "2026-12-02T00:00:00Z"}))
    (msg,) = out["messages"]
    assert msg["in_reply_to"] == sent["internet_message_id"] and msg["automatic"] is False
    assert msg["reply_ref"].startswith(f"minio://{BUCKET}/tenants/{TENANT}/mcp/mail-replies/")
    assert "REPLY-MARKER" not in json.dumps(out)
    key = msg["reply_ref"][len(f"minio://{BUCKET}/"):]
    assert store.objects[(BUCKET, key)] == b"approve REPLY-MARKER"


# ── logs + metrics (R-15, R-17) ──────────────────────────────────────────────


def test_logs_carry_no_address_subject_or_body(url, caplog):
    caplog.set_level(logging.DEBUG)
    _ok(_call(url, "send", "send_tracked_mail", send_args()))
    _err(_call(url, "send", "send_tracked_mail", send_args(to=["x@elsewhere.invalid"])))
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "dispatch_id=d-0001" in text and "recipients=2" in text
    for leak in ("example.com", "elsewhere.invalid", "BODY-MARKER", "Xin duyet", BODY_TEXT):
        assert leak not in text


def test_metrics_series_present(url):
    import urllib.request

    _ok(_call(url, "dispatch", "get_mail_dispatch", {"dispatch_id": "m-1"}))
    with urllib.request.urlopen(url + "/metrics", timeout=5) as resp:  # noqa: S310 - 127.0.0.1
        text = resp.read().decode()
    assert 'agentos_mcp_tool_calls_total{outcome="ok",server="mail-dispatch",' \
           'tool="get_mail_dispatch"}' in text
    assert 'agentos_m365_call_seconds_count{adapter="mock",op="find_dispatch"}' in text
    for series in ("agentos_m365_errors_total", "agentos_m365_token_refresh_total",
                   "agentos_mcp_mail_token_persist_total"):
        assert f"# TYPE {series}" in text
