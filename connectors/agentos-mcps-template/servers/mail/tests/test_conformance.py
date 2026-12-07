"""Each route of the mail server passes the AgentOS MCP conformance checker in --strict
mode with its own key, as a mock and in real mode (mock Graph adapter, in-memory store)."""
from __future__ import annotations

import mcp_conformance as checker
import pytest
import server as mail
from fake_mail import KEYS, MAILBOX, CountingMock, MemoryStore, send_args, with_tenant, write_files

SERVER_KEYS = {"send": "mail", "dispatch": "mail-dispatch", "replies": "mail-replies"}
SAMPLES = {
    "send": {"send_tracked_mail": send_args(dispatch_id="conf-1")},
    "dispatch": {"get_mail_dispatch": {"dispatch_id": "conf-unknown"}},
    "replies": {"list_mail_replies": {"mailbox": MAILBOX, "conversation_id": "conv-x",
                                      "since": "2026-12-01T00:00:00+00:00",
                                      "until": "2026-12-02T00:00:00+00:00"}},
}


def _run(url: str, route: str) -> checker.Report:
    return checker.run(f"{url}/mcp/{route}", server_key=SERVER_KEYS[route], token=KEYS[route],
                       strict=True, probe_writes=True, samples=SAMPLES[route],
                       descriptor_schema=checker.find_descriptor_schema(None))


def _assert_clean(report: checker.Report) -> None:
    failed = [f"{c.id} {c.tool}: {c.message}" for c in report.checks if c.level != checker.PASS]
    assert not failed, failed


def _real(tmp_path):
    return mail.create_app(mock=False, mailbox=MAILBOX, connector=CountingMock(),
                           store=MemoryStore(), store_bucket="agentos", **write_files(tmp_path))


@pytest.mark.parametrize("route", sorted(SERVER_KEYS))
def test_mock_mode_is_conformant(serve, tmp_path, route):
    files = write_files(tmp_path)
    app = mail.create_app(mock=True, **{k: v for k, v in files.items() if k.endswith("_file")})
    _assert_clean(_run(serve(with_tenant(app)), route))


@pytest.mark.parametrize("route", sorted(SERVER_KEYS))
def test_real_mode_is_conformant(serve, tmp_path, route):
    _assert_clean(_run(serve(with_tenant(_real(tmp_path))), route))
