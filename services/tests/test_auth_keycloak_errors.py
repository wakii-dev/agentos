"""TD-0559 — an unreachable Keycloak yields a FIXED 503 message; the transport error
(hostnames, ports, resolver output) is logged server-side, never returned to the client.

Also pins the narrowed exception (TD-0254): only transport errors (``httpx.HTTPError``)
become a 503 — a programming error is not disguised as "Keycloak is down".
"""
from __future__ import annotations

import logging

import httpx
import pytest
from fastapi import HTTPException

from services.api import auth_keycloak

INTERNAL_HOST = "keycloak.agentos-infra.svc.cluster.local:8080"


def _boom(url, **kwargs):
    raise httpx.ConnectError(f"[Errno 111] connection refused to {INTERNAL_HOST}")


def test_unreachable_keycloak_returns_a_fixed_message(monkeypatch, caplog):
    monkeypatch.setattr(httpx, "post", _boom)
    caplog.set_level(logging.WARNING, logger="agentos.api.auth_keycloak")

    with pytest.raises(HTTPException) as excinfo:
        auth_keycloak.keycloak_grant({"grant_type": "password"}, "invalid credentials")

    assert excinfo.value.status_code == 503
    assert excinfo.value.detail == auth_keycloak.KEYCLOAK_UNREACHABLE_DETAIL
    assert INTERNAL_HOST not in str(excinfo.value.detail)
    # The detail is not lost: operators still see it in the server log.
    assert INTERNAL_HOST in caplog.text


def test_a_non_transport_error_is_not_reported_as_keycloak_down(monkeypatch):
    def _bug(url, **kwargs):
        raise TypeError("programming error, not an outage")

    monkeypatch.setattr(httpx, "post", _bug)

    with pytest.raises(TypeError):
        auth_keycloak.keycloak_grant({"grant_type": "password"}, "invalid credentials")
