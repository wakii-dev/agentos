"""Internal shared-secret doors — one dependency PER internal caller.

Carved out of ``auth.py`` (TD-0254, LOC budget) and split per caller for TD-0521:

* ``verify_internal_token`` — browser-worker (and other internal worker) callbacks,
  checked against ``BROWSER_WORKER_INTERNAL_TOKEN``.
* ``verify_edge_token`` — the Edge Gateway's ``/internal/edge/*`` calls, checked against
  ``AGENTOS_EDGE_INTERNAL_TOKEN`` (the variable the gateway itself reads).
* ``verify_bff_token`` — the BFF's ``/internal/bff/*`` login guard (TD-0801), checked
  against ``AGENTOS_BFF_INTERNAL_TOKEN`` (the variable the BFF itself reads).

Before TD-0521 the device-internal routes accepted the browser-worker secret, so the
gateway and the browser worker had to share one token and a leak of either opened both
doors. Each door now accepts ONLY its own secret, and both FAIL CLOSED (401) when their
secret is unset — "internal" is not an access control.

Both are re-exported from ``auth`` (the historical import path).
"""
from __future__ import annotations

import secrets

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config_infra import (
    get_bff_internal_token,
    get_browser_worker_token,
    get_edge_internal_token,
)

#: Own bearer extractor (``auth.bearer`` is identical); kept local so this module
#: imports nothing from ``auth`` ⇒ no import cycle.
_bearer = HTTPBearer(auto_error=False)


def _check_shared_secret(
    creds: HTTPAuthorizationCredentials | None, expected: str
) -> None:
    """The ONE shared-secret check both doors use (fail closed, constant time)."""
    if not expected:
        raise HTTPException(401, "internal token not configured")
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(401, "missing bearer token")
    # Constant-time compare (gating MR2 item A): a plain ``!=`` short-circuits on
    # the first differing byte, leaking token length/prefix via response timing.
    # ``secrets.compare_digest`` compares in time independent of the contents (it
    # also tolerates differing lengths without early-exit). Any mismatch → 401.
    # Compared as UTF-8 BYTES: ``compare_digest`` raises ``TypeError`` on a ``str``
    # holding a non-ASCII character, which a hostile header can carry (latin-1
    # decoded) — that would be a 500, not the 401 this door promises.
    if not secrets.compare_digest(creds.credentials.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(401, "invalid internal token")


def verify_internal_token(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    """FastAPI dependency for internal browser-worker callback endpoints.

    Validates ``Authorization: Bearer <token>`` against ``BROWSER_WORKER_INTERNAL_TOKEN``.

    Returns ``{"worker": "internal"}``. Raises ``HTTPException(401)`` when the variable
    is unset/empty or the supplied token does not match.
    """
    _check_shared_secret(creds, get_browser_worker_token())
    return {"worker": "internal"}


def verify_edge_token(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    """FastAPI dependency for the Edge Gateway's ``/internal/edge/*`` calls (TD-0521).

    Validates ``Authorization: Bearer <token>`` against ``AGENTOS_EDGE_INTERNAL_TOKEN``
    ONLY — the browser-worker token is refused. Returns ``{"worker": "edge-gateway"}``.
    Raises ``HTTPException(401)`` when unset/empty or on mismatch.
    """
    _check_shared_secret(creds, get_edge_internal_token())
    return {"worker": "edge-gateway"}


def verify_bff_token(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    """FastAPI dependency for the BFF's ``/internal/bff/*`` calls (TD-0801).

    Validates ``Authorization: Bearer <token>`` against ``AGENTOS_BFF_INTERNAL_TOKEN``
    ONLY. Returns ``{"worker": "bff"}``. Raises ``HTTPException(401)`` when unset/empty
    or on mismatch.
    """
    _check_shared_secret(creds, get_bff_internal_token())
    return {"worker": "bff"}
