"""TD-0521 — the Edge Gateway's ``/internal/edge/*`` door has its OWN secret.

The gateway presents ``AGENTOS_EDGE_INTERNAL_TOKEN`` (``edge-gateway/src/config.rs``).
Before the fix the API checked those routes against ``BROWSER_WORKER_INTERNAL_TOKEN``,
so the browser-worker secret opened the device channel's core API. Pinned here:

* the browser-worker token is REFUSED on device-internal routes;
* the edge token is accepted there;
* an unset edge token fails CLOSED even when the browser-worker token is configured;
* the browser-worker door does not accept the edge token either (one secret per door).
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from services.api.auth import verify_edge_token, verify_internal_token
from services.tests._de_support import OWNER, device_client, seed_device

EDGE_TOKEN = "edge-token-for-tests"  # noqa: S105 - test fixture, not a secret
BROWSER_TOKEN = "browser-worker-token-for-tests"  # noqa: S105 - test fixture


def _creds(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


@pytest.fixture
def both_secrets(monkeypatch):
    monkeypatch.setenv("AGENTOS_EDGE_INTERNAL_TOKEN", EDGE_TOKEN)
    monkeypatch.setenv("BROWSER_WORKER_INTERNAL_TOKEN", BROWSER_TOKEN)


def test_edge_door_accepts_only_the_edge_secret(both_secrets):
    assert verify_edge_token(_creds(EDGE_TOKEN)) == {"worker": "edge-gateway"}
    with pytest.raises(HTTPException) as exc:
        verify_edge_token(_creds(BROWSER_TOKEN))
    assert exc.value.status_code == 401


def test_browser_worker_door_does_not_accept_the_edge_secret(both_secrets):
    assert verify_internal_token(_creds(BROWSER_TOKEN)) == {"worker": "internal"}
    with pytest.raises(HTTPException) as exc:
        verify_internal_token(_creds(EDGE_TOKEN))
    assert exc.value.status_code == 401


def test_edge_door_fails_closed_when_its_secret_is_unset(monkeypatch):
    monkeypatch.delenv("AGENTOS_EDGE_INTERNAL_TOKEN", raising=False)
    monkeypatch.setenv("BROWSER_WORKER_INTERNAL_TOKEN", BROWSER_TOKEN)
    for token in (BROWSER_TOKEN, ""):
        with pytest.raises(HTTPException) as exc:
            verify_edge_token(_creds(token))
        assert exc.value.status_code == 401


def test_non_ascii_bearer_is_a_401_not_a_500(both_secrets):
    """Review Pass 1 (P3): a header value is latin-1 decoded, so a hostile caller can send
    a non-ASCII token; ``compare_digest`` on such a ``str`` raises TypeError (a 500)."""
    for door in (verify_edge_token, verify_internal_token):
        with pytest.raises(HTTPException) as exc:
            door(_creds("edge-token-for-t\u00e9sts"))
        assert exc.value.status_code == 401


@pytest.fixture
def client(pg_store, both_secrets):
    yield from device_client(pg_store)


def test_device_internal_route_refuses_the_browser_worker_token(client, pg_store):
    c, _ = client
    device_id = seed_device(pg_store, user_sub=OWNER)
    path = f"/internal/edge/devices/{device_id}"

    refused = c.get(path, headers={"Authorization": f"Bearer {BROWSER_TOKEN}"})
    assert refused.status_code == 401, refused.text

    accepted = c.get(path, headers={"Authorization": f"Bearer {EDGE_TOKEN}"})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["device_id"] == device_id
