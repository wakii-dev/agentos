"""Gating MR2 item A — constant-time internal-token compare.

``verify_internal_token`` must validate ``Authorization: Bearer <token>`` against
``BROWSER_WORKER_INTERNAL_TOKEN`` using ``secrets.compare_digest`` (timing-safe)
while preserving the exact prior 401 behavior:
  * unset/empty token   → 401 "internal token not configured"
  * missing/non-bearer  → 401 "missing bearer token"
  * wrong token (any len)→ 401 "invalid internal token"
  * correct token        → {"worker": "internal"}
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from services.api.auth import verify_internal_token


def _creds(token: str, scheme: str = "Bearer") -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme=scheme, credentials=token)


def test_correct_token_passes(monkeypatch):
    monkeypatch.setenv("BROWSER_WORKER_INTERNAL_TOKEN", "s3cret-internal-token")
    assert verify_internal_token(_creds("s3cret-internal-token")) == {"worker": "internal"}


def test_wrong_token_same_length_401(monkeypatch):
    monkeypatch.setenv("BROWSER_WORKER_INTERNAL_TOKEN", "s3cret-internal-token")
    # Same length, different content → must still 401 (constant-time compare).
    with pytest.raises(HTTPException) as ei:
        verify_internal_token(_creds("X3cret-internal-token"))
    assert ei.value.status_code == 401
    assert ei.value.detail == "invalid internal token"


def test_wrong_token_different_length_401(monkeypatch):
    monkeypatch.setenv("BROWSER_WORKER_INTERNAL_TOKEN", "s3cret-internal-token")
    # compare_digest tolerates differing lengths without early-exit → 401.
    with pytest.raises(HTTPException) as ei:
        verify_internal_token(_creds("short"))
    assert ei.value.status_code == 401
    assert ei.value.detail == "invalid internal token"


def test_unset_token_401(monkeypatch):
    monkeypatch.delenv("BROWSER_WORKER_INTERNAL_TOKEN", raising=False)
    with pytest.raises(HTTPException) as ei:
        verify_internal_token(_creds("anything"))
    assert ei.value.status_code == 401
    assert ei.value.detail == "internal token not configured"


def test_missing_creds_401(monkeypatch):
    monkeypatch.setenv("BROWSER_WORKER_INTERNAL_TOKEN", "s3cret-internal-token")
    with pytest.raises(HTTPException) as ei:
        verify_internal_token(None)
    assert ei.value.status_code == 401
    assert ei.value.detail == "missing bearer token"


def test_non_bearer_scheme_401(monkeypatch):
    monkeypatch.setenv("BROWSER_WORKER_INTERNAL_TOKEN", "s3cret-internal-token")
    with pytest.raises(HTTPException) as ei:
        verify_internal_token(_creds("s3cret-internal-token", scheme="Basic"))
    assert ei.value.status_code == 401
    assert ei.value.detail == "missing bearer token"
