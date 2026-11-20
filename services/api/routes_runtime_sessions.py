"""Runtime session read + write — the service-principal door to a bound login session.

Moved out of ``routes_portal_catalog`` (route 400-LOC budget, HR-07b AD-9), which
re-exports :func:`runtime_read_session` for existing importers. The worker runtime
reaches these only through ``services/runtime/runtime_session_client``:

* ``POST`` — read a bound session's storage_state (R-03/R-09) and its
  ``credential_generation``;
* ``PUT``  — write a storage_state the runtime refreshed back (HR-07b R-4), only while
  the session is still at the generation the read returned.

Both pass the same three gates (:func:`_caller_worker` + :func:`_authorize`): TENANT
from the token's ``chain`` claim, worker BINDING, BYOT O-5 RUNNER = owner. Harness:
**Security** (owner-only, portal origin only, no cookie value in a response/log/audit)
· **Governance** (``awaiting_login``) · **Observability** (``session.refreshed`` audit).
"""
from __future__ import annotations

import json
import time
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .auth import Principal, require_service_principal
from .routes_sessions import _get_store, _get_vault

router = APIRouter(tags=["sessions"])

#: Audit event of a runtime write-back (R-4). Its payload never carries a cookie.
REFRESHED_EVENT = "session.refreshed"
REFRESH_REASON = "token_refresh"
GENERATION_CONFLICT = "SESSION_GENERATION_CONFLICT"
#: A cookie domain echoed in a 422 is cut to the DNS name limit.
_MAX_DOMAIN_ECHO = 253
#: Body caps of a write-back (M-3) — far above a real portal state, far below a DoS.
MAX_COOKIES = 300
MAX_STATE_BYTES = 1_000_000


class RuntimeSessionReadBody(BaseModel):
    worker_id: str
    #: WHO the run acts for (initiator / schedule creator). BYOT O-5 gate is the vault.
    on_behalf_of: str | None = None


class RuntimeSessionWriteBody(RuntimeSessionReadBody):
    #: The ``credential_generation`` the read returned — strict (no ``"1"`` / ``True``).
    expected_generation: int = Field(strict=True, ge=0)
    #: Playwright ``{cookies, origins}``; checked against the session's portal below.
    storage_state: dict


def _forbidden(message: str) -> HTTPException:
    return HTTPException(403, {"error": "SESSION_FORBIDDEN", "message": message})


def _caller_worker(body: RuntimeSessionReadBody, p: Principal) -> str:
    """The body's ``worker_id`` once the token may act for it in a tenant."""
    worker_id = (body.worker_id or "").strip()
    if not worker_id:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {"worker_id": "required"}})
    # If the token is scoped to a specific worker, the body cannot widen it.
    if p.worker_id and p.worker_id != worker_id:
        raise _forbidden("token worker_id does not match requested worker_id")
    # Stage 3I: the runtime token must be tenant-scoped (per-chain service client
    # carrying a `chain` claim). Reject a tenant-less runtime token so a global
    # fetch worker cannot be used to read a session outside the token's chain.
    if not p.tenant_id:
        raise _forbidden("runtime token has no chain/tenant claim")
    return worker_id


def _authorize(vault: Any, session_key: str, body: RuntimeSessionReadBody, p: Principal,
               worker_id: str, *, action: str) -> bytes:
    """The session blob, through the vault's service gate (tenant + binding + runner)."""
    try:
        blob = vault.get(
            session_key, actor=p.username, roles=p.roles,
            task_id=worker_id, action=action,
            caller_kind="service", caller_worker_id=worker_id,
            tenant_id=p.tenant_id,
            on_behalf_of=(body.on_behalf_of or "").strip() or None,
        )
    except PermissionError as exc:
        from services.runtime.session_runner_gate import awaiting_login_detail
        from services.runtime.session_vault import RUNNER_NOT_OWNER_REASON

        if str(exc) == RUNNER_NOT_OWNER_REASON:
            # BYOT O-5: do NOT fall back to the bound session — report the refusal
            # with the code + portal the person must log in to, so the run surfaces
            # a resolvable "awaiting_login" step instead of acting as someone else.
            raise HTTPException(403, awaiting_login_detail(
                vault, session_key, p.tenant_id, str(exc)))
        raise _forbidden(str(exc))
    if not blob:
        raise HTTPException(404, {"error": "SESSION_NOT_FOUND"})
    return blob


@router.post("/runtime/sessions/{session_key}/storage-state")
async def runtime_read_session(
    session_key: str, body: RuntimeSessionReadBody,
    p: Principal = Depends(require_service_principal),
) -> dict:
    """Return a bound session's storage_state to the worker runtime.

    Auth (per-chain service principal, Stage 3I): a runtime token from
    ``agentos-runtime-<chain>`` only. Three gates, all enforced:
      1. TENANT — the token's ``chain`` claim must match the session's tenant
         (``vault.get`` denies cross-tenant; a chain-less token is rejected here).
      2. BINDING — the session must be bound to the requested ``worker_id``.
      3. RUNNER (BYOT O-5) — for a person's login session, ``on_behalf_of`` must be
         that person: the binding is global to a fetch worker, so 1+2 alone would
         let person B's run replay person A's portal session.

    Note: the runtime clients carry a ``chain`` claim but no per-worker
    (``worker_id``) claim, so the body ``worker_id`` is trusted and the
    session↔worker binding + tenant scope are the authority. The
    ``p.worker_id``-vs-body guard is defense-in-depth for a future
    per-worker-scoped token.

    ``credential_generation`` (HR-07b R-4) is what a write-back must send as
    ``expected_generation``. It is read BEFORE the blob: a re-login landing in between
    then pairs a NEWER blob with an OLDER generation (the write 409s, the runtime
    re-reads), never an older blob with a newer generation (which would let a refresh
    of the old state overwrite the person's new login).
    """
    worker_id = _caller_worker(body, p)
    vault = _get_vault()
    # The vault's one generation reader; tenant-scoped (another tenant's row ⇒ None,
    # nothing decrypted). Nothing from it is returned unless the gates below pass.
    ctx = vault.probe_context(session_key, tenant_id=p.tenant_id)
    blob = _authorize(vault, session_key, body, p, worker_id, action="read")
    if ctx is None:  # the row appeared after the generation read: not there "as of" it
        raise HTTPException(404, {"error": "SESSION_NOT_FOUND"})
    generation = ctx.credential_generation
    if isinstance(generation, bool) or not isinstance(generation, int):
        raise HTTPException(500, {"error": "SESSION_CORRUPT"})
    from services.runtime.session_vault import decode_session_blob
    payload = decode_session_blob(blob)
    if not payload:  # blob was non-empty (checked above) → corrupt
        raise HTTPException(500, {"error": "SESSION_CORRUPT"})
    src = payload.get("storage_state") if isinstance(payload.get("storage_state"), dict) else payload
    cookies = src.get("cookies") if isinstance(src.get("cookies"), list) else []
    origins = src.get("origins") if isinstance(src.get("origins"), list) else []
    # `storage_state` — clean {cookies,origins} for browser replay (new workers).
    # `session` — full decrypted payload (cookies + jwt + sessionStorage) for the
    # tax-reconciliation clients (CqtClient/BI/e-invoice) that need more than
    # cookies. Both go only to the authenticated service principal.
    return {
        "storage_state": {"cookies": cookies, "origins": origins},
        "session": payload,
        "credential_generation": generation,
    }


def _portal_login_url(vault: Any, meta: dict, tenant_id: str) -> str:
    """The portal ``login_url`` of the session — its ``source_system`` in the tenant's
    catalog (the lookup the runtime read uses, ``portal_session_api``). No portal / no
    login_url ⇒ 422: the write cannot be checked, so it is refused."""
    slug = meta.get("source_system")
    portal = vault.get_portal(slug, tenant_id=tenant_id) if slug else None
    login_url = str((portal or {}).get("login_url") or "")
    if not urlsplit(login_url).hostname:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {
            "source_system": "the session's portal has no login_url in the catalog"}})
    return login_url


def _check_caps(raw: dict) -> None:
    """Bound the body before any work on it (the runtime calls the API in-cluster,
    behind no ingress body limit). The 422 names the limit, never a value."""
    cookies = raw.get("cookies")
    if isinstance(cookies, list) and len(cookies) > MAX_COOKIES:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {
            "storage_state.cookies": f"more than {MAX_COOKIES} cookies"}})
    if len(json.dumps(raw).encode("utf-8")) > MAX_STATE_BYTES:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {
            "storage_state": f"larger than {MAX_STATE_BYTES} bytes serialized"}})


def _merged(old_blob: bytes, state: dict) -> dict:
    """The stored session payload with ONLY ``cookies`` / ``origins`` replaced by the
    validated ``state`` — every other field (``jwt``, ``sessionStorage``, …) is kept, in
    the shape the blob already has (nested ``storage_state`` or flat, the rule of
    ``session_state.extract_storage_state``). A corrupt old blob ⇒ 500, like the read."""
    from services.runtime.session_vault import decode_session_blob

    old = decode_session_blob(old_blob)
    if not old:
        raise HTTPException(500, {"error": "SESSION_CORRUPT"})
    if isinstance(old.get("storage_state"), dict):
        return {**old, "storage_state": {**old["storage_state"], **state}}
    return {**old, **state}


def _portal_state(raw: dict, *, login_url: str) -> dict:
    """``raw`` as the stored ``{cookies, origins}`` — or 422 naming every offending
    field. A cookie must domain-match the portal host by the SAME rule the runtime
    narrows with (``portal_session_helpers.domain_match``, RFC 6265: a parent domain such
    as ``.fpt.com`` is the portal's), an origin must equal the portal's origin. Errors
    name the field and the domain/origin, never a cookie name or value."""
    from services.runtime.activities.portal_session_helpers import domain_match, same_origin

    host = (urlsplit(login_url).hostname or "").lower()
    cookies, origins = raw.get("cookies"), raw.get("origins")
    origins = [] if origins is None else origins
    fields: dict[str, str] = {}
    for name, items in (("cookies", cookies), ("origins", origins)):
        if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
            fields[f"storage_state.{name}"] = "must be a list of objects"
    if not fields and not cookies:
        fields["storage_state.cookies"] = f"no cookie of portal host {host!r}"
    if not fields:
        for i, c in enumerate(cookies):
            if not domain_match(host, c.get("domain")):
                dom = str(c.get("domain") or "")[:_MAX_DOMAIN_ECHO]
                fields[f"storage_state.cookies[{i}].domain"] = (
                    f"{dom!r} is not on portal host {host!r}")
        for i, o in enumerate(origins):
            if not same_origin(str(o.get("origin") or ""), login_url):
                org = str(o.get("origin") or "")[:_MAX_DOMAIN_ECHO]
                fields[f"storage_state.origins[{i}].origin"] = (
                    f"{org!r} is not the portal origin")
    if fields:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": fields})
    return {"cookies": cookies, "origins": origins}


@router.put("/runtime/sessions/{session_key}/storage-state")
async def runtime_write_session(
    session_key: str, body: RuntimeSessionWriteBody,
    p: Principal = Depends(require_service_principal),
) -> dict:
    """Write a refreshed storage_state back to a bound login session (HR-07b R-4).

    The read's three gates first (same helpers, the vault decides), then:
      4. PERSONAL SESSION — only a person's login session (never an ``api_cred:`` /
         ``social_token:`` machine credential) is a browser state the runtime refreshes;
      5. OWNER, STRICT — ``on_behalf_of`` is required and must be the session owner
         even on an owner-delegated ``service_eligible`` binding: that delegation is for
         unattended REUSE (a read); replacing the person's credential is never
         delegated (a planted session would be session fixation). The owner and the
         binding are re-pinned in the UPDATE (no gate→write TOCTOU);
      6. PORTAL ORIGIN + CAPS — every cookie/origin on the session's portal, at most
         :data:`MAX_COOKIES` cookies and :data:`MAX_STATE_BYTES` serialized (422);
      7. GENERATION — ``expected_generation`` must still be the stored
         ``credential_generation`` (one atomic conditional UPDATE): a refresh never
         overwrites a newer login of the person (409, session unchanged).
    Only ``cookies`` / ``origins`` of the stored payload are replaced; its other fields
    (``jwt``, ``sessionStorage``) are kept. The expiry is re-derived from the new state
    (``_session_ttl_seconds``). Audited ``session.refreshed`` with the key + new
    generation only.
    """
    from services.runtime.session_runner_gate import awaiting_login_detail
    from services.runtime.session_vault import RUNNER_NOT_OWNER_REASON, is_personal_login_session

    from ._sessions_helpers import _session_ttl_seconds

    worker_id = _caller_worker(body, p)
    if not is_personal_login_session(session_key):
        raise _forbidden("only a person's login session can be written back")
    on_behalf_of = (body.on_behalf_of or "").strip()
    if not on_behalf_of:
        raise _forbidden("on_behalf_of is required to write a session back")
    _check_caps(body.storage_state)
    vault = _get_vault()
    old_blob = _authorize(vault, session_key, body, p, worker_id, action="write")
    meta = vault.read_meta(session_key, tenant_id=p.tenant_id) or {}
    if on_behalf_of != meta.get("actor"):
        raise HTTPException(403, awaiting_login_detail(
            vault, session_key, p.tenant_id, RUNNER_NOT_OWNER_REASON))
    login_url = _portal_login_url(vault, meta, p.tenant_id)
    state = _portal_state(body.storage_state, login_url=login_url)
    ttl = _session_ttl_seconds(state)
    generation = vault.put_if_generation(
        session_key, json.dumps(_merged(old_blob, state)).encode("utf-8"),
        expected_generation=body.expected_generation, tenant_id=p.tenant_id,
        actor=on_behalf_of, worker_id=worker_id, ttl_seconds=ttl,
    )
    if generation is None:
        raise HTTPException(409, {"error": GENERATION_CONFLICT,
                                  "message": "session changed since it was read"})
    _get_store().audit(actor=p.username, event_type=REFRESHED_EVENT, tenant_id=p.tenant_id,
                       payload={"session_key": session_key, "credential_generation": generation,
                                "reason": REFRESH_REASON})
    # No TTL signal ⇒ the vault kept the old expiry (COALESCE, like ``put``); it was
    # still in the future — an expired session fails the read gate above.
    expires_at = (time.time() + ttl) if ttl else meta.get("expires_at")
    return {"credential_generation": generation, "expires_at": expires_at}
