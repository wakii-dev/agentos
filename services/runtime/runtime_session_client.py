"""Runtime-side client for reading bound sessions via the authenticated API.

The worker runtime (workers) no longer reads the session vault directly — it
authenticates as the per-chain ``agentos-runtime-<chain>`` Keycloak service
principal (Stage 3I) and calls the API's ``/runtime/sessions/{key}/storage-state``
endpoint (Stage 3A). This keeps a single audited access path and lets the API
enforce BOTH the worker↔session binding AND tenant scope (the token's ``chain``
claim must match the session's tenant).

Config from env:
  - AGENTOS_API_INTERNAL_URL   (default: http://agentos-api.ho-agentos.svc.cluster.local:8000)
  - (+ Keycloak client-credentials env consumed by KeycloakServiceClient)
"""
from __future__ import annotations

import logging

import httpx

from .keycloak_client import get_runtime_keycloak_client

logger = logging.getLogger(__name__)


class RuntimeSessionError(Exception):
    """Raised when a bound session cannot be read (forbidden/missing/expired)."""

    def __init__(self, status: int, code: str, message: str = "") -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message


def _api_base() -> str:
    from services.api.config import get_api_internal_url
    return get_api_internal_url().rstrip("/")


def fetch_session(session_key: str, worker_id: str, chain: str | None = None) -> dict:
    """Fetch a bound session for ``worker_id`` via the runtime endpoint.

    ``chain`` (Stage 3I): the run's tenant — selects the per-chain runtime client
    (``agentos-runtime-<chain>``) so the token carries a verifiable ``chain``
    claim and the API enforces tenant on the read. The API rejects a chain-less
    runtime token, so callers must pass the run's chain.

    Returns the API payload ``{"storage_state": {...}, "session": {...}}``.
    Raises RuntimeSessionError on 4xx (forbidden/not-found) so callers can map
    to a SESSION_EXPIRED/forbidden job result. The Keycloak token is minted +
    cached by KeycloakServiceClient; the client secret never leaves env.

    NOTE: this is SYNC (blocking ``httpx.post``). Async callers (the recording-replay
    path in ``browser_worker._handle``, the ``live_fetch`` activity) MUST call it via
    ``await asyncio.to_thread(fetch_session, ...)`` so the blocking POST runs off the
    event loop — calling it directly on the loop starves it and, under memory
    pressure, turns into a ConnectTimeout.
    """
    url = f"{_api_base()}/runtime/sessions/{session_key}/storage-state"
    headers = get_runtime_keycloak_client(chain).auth_header()
    resp = httpx.post(url, headers=headers, json={"worker_id": worker_id}, timeout=15.0)
    if resp.status_code == 200:
        return resp.json()
    # Map error bodies; do NOT log token/cookies.
    code = "UNKNOWN"
    try:
        detail = resp.json().get("detail")
        if isinstance(detail, dict):
            code = detail.get("error", code)
        elif isinstance(detail, str):
            code = detail
    except Exception:
        pass
    logger.warning("runtime session fetch failed: %s %s (worker=%s)", resp.status_code, code, worker_id)
    raise RuntimeSessionError(resp.status_code, code)
