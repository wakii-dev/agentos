"""Runtime-side client for reading bound sessions (and writing a refreshed one back,
HR-07b R-4) via the authenticated API.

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
    """Raised when a bound session cannot be read (forbidden/missing/expired).

    ``code`` is the API's bounded error code. For a BYOT refusal
    (``SESSION_NOT_OWNED_BY_RUNNER``) the API also returns ``resolution_code``
    (``awaiting_login``) plus ``source_system`` / ``target_url`` — WHERE the person
    has to log in — so the caller can fail the step RESOLVABLY instead of guessing.
    """

    def __init__(self, status: int, code: str, message: str = "", *,
                 resolution_code: str | None = None,
                 source_system: str | None = None,
                 target_url: str | None = None) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.resolution_code = resolution_code
        self.source_system = source_system
        self.target_url = target_url


def _api_base() -> str:
    from services.api.config import get_api_internal_url
    return get_api_internal_url().rstrip("/")


def fetch_session(session_key: str, worker_id: str, chain: str | None = None,
                  on_behalf_of: str | None = None) -> dict:
    """Fetch a bound session for ``worker_id`` via the runtime endpoint.

    ``chain`` (Stage 3I): the run's tenant — selects the per-chain runtime client
    (``agentos-runtime-<chain>``) so the token carries a verifiable ``chain``
    claim and the API enforces tenant on the read. The API rejects a chain-less
    runtime token, so callers must pass the run's chain.

    ``on_behalf_of`` (BYOT O-5): the person the run acts for (run initiator, or the
    schedule's creator). The vault refuses a service read of that person's login
    session unless it is made on their behalf, so a run started by B can never
    replay A's portal session. Omitting it is NOT a soft default — the API answers
    403 ``SESSION_NOT_OWNED_BY_RUNNER``.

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
    body: dict = {"worker_id": worker_id}
    if on_behalf_of:
        body["on_behalf_of"] = on_behalf_of
    resp = httpx.post(url, headers=headers, json=body, timeout=15.0)
    if resp.status_code == 200:
        return resp.json()
    raise _session_error(resp, "fetch", worker_id)


def write_session(session_key: str, worker_id: str, *, chain: str | None,
                  on_behalf_of: str | None, expected_generation: int,
                  storage_state: dict) -> dict:
    """Write a refreshed ``storage_state`` back to a bound session (HR-07b R-4).

    Same auth + gates as :func:`fetch_session` (per-chain runtime token, worker binding,
    ``on_behalf_of`` = the session's owner). ``expected_generation`` is the
    ``credential_generation`` the read returned: when the person logged in again
    meanwhile the API answers 409 and this raises
    ``RuntimeSessionError(status=409, code="SESSION_GENERATION_CONFLICT")`` — the caller
    re-reads instead of overwriting the newer login. Only the portal's own cookies and
    origins are accepted (else 422 ``VALIDATION_ERROR``).

    Returns ``{"credential_generation": int, "expires_at": float | None}``. SYNC like
    :func:`fetch_session` — async callers go through ``asyncio.to_thread``. Never logs
    the storage_state.
    """
    url = f"{_api_base()}/runtime/sessions/{session_key}/storage-state"
    headers = get_runtime_keycloak_client(chain).auth_header()
    body: dict = {"worker_id": worker_id, "expected_generation": expected_generation,
                  "storage_state": storage_state}
    if on_behalf_of:
        body["on_behalf_of"] = on_behalf_of
    resp = httpx.put(url, headers=headers, json=body, timeout=15.0)
    if resp.status_code == 200:
        return resp.json()
    raise _session_error(resp, "write", worker_id)


def _session_error(resp, what: str, worker_id: str) -> RuntimeSessionError:
    """The non-200 answer of the runtime session API as a :class:`RuntimeSessionError`
    (bounded code + the BYOT awaiting-login hint). Logs status + code only — never the
    token, cookies or the request body."""
    code = "UNKNOWN"
    resolution_code = source_system = target_url = None
    try:
        detail = resp.json().get("detail")
        if isinstance(detail, dict):
            code = detail.get("error", code)
            resolution_code = detail.get("code")
            source_system = detail.get("source_system")
            target_url = detail.get("target_url")
        elif isinstance(detail, str):
            code = detail
    except Exception:
        pass
    logger.warning("runtime session %s failed: %s %s (worker=%s)", what, resp.status_code,
                   code, worker_id)
    return RuntimeSessionError(resp.status_code, code, resolution_code=resolution_code,
                               source_system=source_system, target_url=target_url)
