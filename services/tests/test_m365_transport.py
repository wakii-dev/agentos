"""HttpGatewayTransport: URL pre-checks, gateway pass-through, retry and error mapping.

Spec docs/specs/m365-connector.html R-3, R-6. No network and no real sleeping: ``fetch``
is replaced by a scripted fake and ``sleep``/``jitter`` are injected.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.activities.api_fetch import ApiFetchError
from services.runtime.m365_connector import M365Error, TransportResult
from services.runtime.m365_connector.http_transport import HttpGatewayTransport
from services.runtime.tools import http_gateway
from services.runtime.tools.http_gateway import HttpFetchResult

GOOD_URL = "https://graph.microsoft.com/v1.0/me"
MAILBOX_URL = "https://graph.microsoft.com/v1.0/users/alice@corp.com/messages"


def _run(coro):
    return asyncio.run(coro)


class Script:
    """Replays a list of HttpFetchResult / Exception items as ``fetch`` calls."""

    def __init__(self, items):
        self.items = list(items)
        self.calls = []

    async def __call__(self, client, method, url, **kw):
        self.calls.append({"method": method, "url": url, **kw})
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _res(status, body=b""):
    return HttpFetchResult(status_code=status, body=body)


@pytest.fixture
def sleeps():
    return []


@pytest.fixture
def make(monkeypatch, sleeps):
    def _make(items, **kw):
        script = Script(items)
        monkeypatch.setattr(http_gateway, "fetch", script)

        async def fake_sleep(d):
            sleeps.append(d)

        kw.setdefault("sleep", fake_sleep)
        kw.setdefault("jitter", lambda d: d)
        return HttpGatewayTransport(**kw), script

    return _make


def _call(transport, url=GOOD_URL, retry=True, **kw):
    return _run(transport.request("GET", url, headers={"Authorization": "Bearer x"},
                                  cap=1000, retry=retry, **kw))


def _reason(transport, url=GOOD_URL, retry=True):
    with pytest.raises(M365Error) as ei:
        _call(transport, url, retry)
    return ei.value


# ── pre-checks ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("url", [
    "http://graph.microsoft.com/v1.0/me",
    "https://evil.example.com/v1.0/me",
    "https://graph.microsoft.com.evil.com/v1.0/me",
])
def test_bad_url_is_config_error_without_fetch(make, url):
    t, script = make([])
    assert _reason(t, url).reason == "config"
    assert script.calls == []


def test_empty_allowlist_rejected_at_construction():
    with pytest.raises(M365Error) as ei:
        HttpGatewayTransport(allowed_hosts=(), jitter=lambda d: d)
    assert ei.value.reason == "config"


# ── pass-through ────────────────────────────────────────────────────────────

def test_fetch_receives_policy_and_arguments(make):
    t, script = make([_res(200, b"{}")])
    out = _run(t.request("POST", GOOD_URL, headers={"X": "1"}, params={"$top": 5},
                         json={"a": 1}, cap=777, retry=False))
    assert out == TransportResult(status_code=200, body=b"{}")
    call = script.calls[0]
    assert call["method"] == "POST" and call["url"] == GOOD_URL
    assert call["policy"].redirect == "reject"
    assert call["policy"].allowed_hosts == frozenset({"graph.microsoft.com"})
    assert call["headers"] == {"X": "1"}
    assert call["params"] == {"$top": 5}
    assert call["json_body"] == {"a": 1}
    assert call["cap"] == 777


@pytest.mark.parametrize("status", [200, 204, 401, 403, 404, 400])
def test_status_returned_without_raising_and_not_retried(make, sleeps, status):
    t, script = make([_res(status, b"b")])
    assert _call(t).status_code == status
    assert len(script.calls) == 1 and sleeps == []


# ── retry ───────────────────────────────────────────────────────────────────

def test_retry_on_503_429_then_200_with_exponential_backoff(make, sleeps):
    t, script = make([_res(503), _res(429), _res(200, b"ok")])
    out = _call(t)
    assert out.status_code == 200 and out.body == b"ok"
    assert len(script.calls) == 3
    assert sleeps == [1.0, 2.0]


def test_no_retry_flag_means_single_attempt(make, sleeps):
    t, script = make([_res(503)])
    assert _call(t, retry=False).status_code == 503
    assert len(script.calls) == 1 and sleeps == []


def test_retry_exhaustion_returns_last_response(make, sleeps):
    t, script = make([_res(503), _res(503), _res(502)], retry_attempts=3)
    assert _call(t).status_code == 502
    assert len(script.calls) == 3 and sleeps == [1.0, 2.0]


def test_attempts_floor_is_one(make):
    t, script = make([_res(503)], retry_attempts=0)
    assert _call(t).status_code == 503
    assert len(script.calls) == 1


def test_backoff_is_capped_at_30_seconds(make, sleeps):
    t, _ = make([_res(503)] * 8 + [_res(200)], retry_attempts=9)
    assert _call(t).status_code == 200
    assert sleeps == [1.0, 2.0, 4.0, 8.0, 16.0, 30.0, 30.0, 30.0]


# ── ApiFetchError mapping ───────────────────────────────────────────────────

@pytest.mark.parametrize("reason", ["ssrf", "redirect"])
def test_blocked_reasons_map_to_config_and_are_not_retried(make, sleeps, reason):
    t, script = make([ApiFetchError("x", reason=reason)])
    assert _reason(t, retry=True).reason == "config"
    assert len(script.calls) == 1 and sleeps == []


def test_oversize_maps_to_oversize(make):
    t, _ = make([ApiFetchError("x", reason="oversize")])
    assert _reason(t).reason == "oversize"


def test_transport_fault_retried_then_transient(make, sleeps):
    t, script = make([ApiFetchError("x")] * 3, retry_attempts=3)
    assert _reason(t).reason == "transient"
    assert len(script.calls) == 3 and sleeps == [1.0, 2.0]


def test_transport_fault_recovers_on_later_attempt(make):
    t, script = make([ApiFetchError("x"), _res(200)])
    assert _call(t).status_code == 200 and len(script.calls) == 2


def test_transport_fault_without_retry_raises_immediately(make, sleeps):
    t, script = make([ApiFetchError("x")])
    assert _reason(t, retry=False).reason == "transient"
    assert len(script.calls) == 1 and sleeps == []


# ── privacy ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("item", [
    ApiFetchError(MAILBOX_URL, reason="ssrf"),
    ApiFetchError(MAILBOX_URL, reason="oversize"),
    ApiFetchError(MAILBOX_URL, reason="error"),
])
def test_error_messages_never_contain_url_or_mailbox(make, item):
    t, _ = make([item])
    msg = str(_reason(t, MAILBOX_URL, retry=False))
    assert "alice" not in msg and "corp.com" not in msg and "http" not in msg


def test_precheck_error_does_not_leak_mailbox(make):
    t, _ = make([])
    msg = str(_reason(t, "http://graph.microsoft.com/v1.0/users/alice@corp.com/messages"))
    assert "alice" not in msg
