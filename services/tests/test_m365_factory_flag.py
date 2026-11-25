"""M365 feature flag, tunables and the mock-vs-Graph factory.

Spec docs/specs/m365-connector.html R-9. ``tenant_id`` is always None so no DB is read.
"""
from __future__ import annotations

import asyncio

import pytest

from services.api import config_integrations as config
from services.runtime import m365_connector as pkg
from services.runtime.m365_connector import (
    GraphM365Connector,
    M365Error,
    MockM365Connector,
    StaticTokenProvider,
    TransportResult,
    get_m365_connector,
)

LIVE = "AGENTOS_M365_LIVE"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in (LIVE, "AGENTOS_M365_TIMEOUT_S", "AGENTOS_M365_RETRY_ATTEMPTS",
                 "AGENTOS_M365_MAX_RESPONSE_BYTES"):
        monkeypatch.delenv(name, raising=False)


class FakeTransport:
    async def request(self, method, url, **kw):
        return TransportResult(200, b"{}")


# ── flag ────────────────────────────────────────────────────────────────────

def test_live_defaults_off_with_default_source():
    assert config.m365_live() is False
    assert config.m365_live_source() == "default"


@pytest.mark.parametrize("raw,expected", [
    ("true", True), ("TRUE", True), ("True", True),
    ("false", False), ("1", False), ("yes", False), ("", False),
])
def test_live_only_true_enables(monkeypatch, raw, expected):
    monkeypatch.setenv(LIVE, raw)
    assert config.m365_live() is expected
    assert config.m365_live_source() == "env"


# ── tunables ────────────────────────────────────────────────────────────────

def test_tunable_defaults():
    assert config.m365_timeout_s() == 30
    assert config.m365_retry_attempts() == 3
    assert config.m365_max_response_bytes() == 4194304


def test_tunable_env_overrides(monkeypatch):
    monkeypatch.setenv("AGENTOS_M365_TIMEOUT_S", "12")
    monkeypatch.setenv("AGENTOS_M365_RETRY_ATTEMPTS", "5")
    monkeypatch.setenv("AGENTOS_M365_MAX_RESPONSE_BYTES", "2048")
    assert (config.m365_timeout_s(), config.m365_retry_attempts(),
            config.m365_max_response_bytes()) == (12, 5, 2048)


@pytest.mark.parametrize("raw", ["abc", "-4", "0", "", "  ", "1.5"])
def test_junk_or_non_positive_falls_back(monkeypatch, raw):
    monkeypatch.setenv("AGENTOS_M365_TIMEOUT_S", raw)
    monkeypatch.setenv("AGENTOS_M365_RETRY_ATTEMPTS", raw)
    assert config.m365_timeout_s() == 30
    assert config.m365_retry_attempts() == 3


def test_max_bytes_below_minimum_falls_back(monkeypatch):
    monkeypatch.setenv("AGENTOS_M365_MAX_RESPONSE_BYTES", "1023")
    assert config.m365_max_response_bytes() == 4194304
    monkeypatch.setenv("AGENTOS_M365_MAX_RESPONSE_BYTES", "1024")
    assert config.m365_max_response_bytes() == 1024


# ── factory ─────────────────────────────────────────────────────────────────

def test_flag_off_returns_mock():
    assert isinstance(get_m365_connector(), MockM365Connector)


def test_flag_explicit_false_returns_mock_even_with_tokens(monkeypatch):
    monkeypatch.setenv(LIVE, "false")
    conn = get_m365_connector(tokens=StaticTokenProvider("t"), transport=FakeTransport())
    assert isinstance(conn, MockM365Connector)


def test_flag_on_without_tokens_is_config_error(monkeypatch):
    monkeypatch.setenv(LIVE, "true")
    with pytest.raises(M365Error) as ei:
        get_m365_connector()
    assert ei.value.reason == "config"


def test_flag_on_with_tokens_returns_graph(monkeypatch):
    monkeypatch.setenv(LIVE, "true")
    conn = get_m365_connector(tokens=StaticTokenProvider("t"))
    assert isinstance(conn, GraphM365Connector)
    assert conn.adapter_name == "graph"


def test_flag_on_uses_injected_transport(monkeypatch):
    monkeypatch.setenv(LIVE, "true")
    calls = []

    class Spy(FakeTransport):
        async def request(self, method, url, **kw):
            calls.append((method, url))
            return TransportResult(200, b'{"id":"1","mail":"a@b.co"}')

    conn = get_m365_connector(tokens=StaticTokenProvider("t"), transport=Spy())
    asyncio.run(conn.whoami())
    assert len(calls) == 1 and calls[0][0] == "GET"
    assert calls[0][1].startswith("https://graph.microsoft.com/")


# ── re-exports ──────────────────────────────────────────────────────────────

def test_all_names_are_importable():
    missing = [n for n in pkg.__all__ if not hasattr(pkg, n)]
    assert missing == []
