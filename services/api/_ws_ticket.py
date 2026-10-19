"""Short-lived, resource-scoped, signed WebSocket tickets (TD-0148).

The recording/session live-capture WebSocket used to carry a full, long-lived
bearer JWT in the query string (``?token=<jwt>``): logged by every nginx access
log / proxy hop, replayable for the whole ~8h token TTL, and scoped to the WHOLE
API (any endpoint) rather than the one socket. This module mints a NARROW
alternative — a stateless HMAC-SHA256 ticket that is (a) short-lived (60s), (b)
bound to ONE resource (``scope``), and (c) verifiable on ANY api pod without any
shared state, so the owner-proxy hop (which re-validates on a 2nd pod) still works.

Wire form:
    ``base64url(payload_json).base64url(sig)``  where
    ``sig = HMAC-SHA256(key, base64url(payload_json))``.

Signing key — DERIVED, not new config (config.py is at its ratchet ceiling):
    ``key = HMAC-SHA256(base, b"agentos-ws-ticket-v1")`` where ``base`` is the
    session-vault key (shared across all pods) or, in a dev tier, the dev JWT
    secret. The label domain-separates it so the ws-ticket key can NEVER collide
    with the vault's own use of the same base secret. Every pod derives the SAME
    key from the SAME shared base → any pod (incl. the owner-proxy target)
    verifies the SAME ticket (multi-use within the TTL, NOT strict single-use).

This is ADDITIVE: the JWT ``?token=`` path is kept everywhere for backward-compat;
the ticket is preferred by the FE and takes precedence on WS accept. The ticket
and the derived key are NEVER logged.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from .auth import Principal
from .config import JWT_DEV_SECRET, get_vault_key

#: Ticket time-to-live in seconds. Deliberately tiny — it only has to survive the
#: FE mint→connect round-trip plus the single owner-proxy re-verify hop.
TICKET_TTL_SECONDS = 60

#: Domain-separation label mixed into the derived key so the ws-ticket key can
#: never equal any other use (esp. the vault's) of the same base secret.
_TICKET_KEY_LABEL = b"agentos-ws-ticket-v1"

#: Payload schema version — ``verify`` accepts only this exact value.
_TICKET_VERSION = 1


class WsTicketUnavailable(Exception):
    """Raised by :func:`mint_ws_ticket` when no signing key can be derived (no
    vault key AND no dev JWT secret). The mint endpoints map this to HTTP 503 so
    the FE cleanly falls back to the legacy ``?token=`` JWT path — never a 500."""


def _b64url_encode(raw: bytes) -> str:
    """URL-safe base64 WITHOUT padding (compact + query-string safe)."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    """Inverse of :func:`_b64url_encode` — re-pad then URL-safe-decode."""
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def _ticket_key() -> bytes | None:
    """Derive the HMAC signing key shared by every api pod, or ``None`` when no
    base secret is configured.

    ``get_vault_key()`` RETURNS ``''``/``None`` when the vault key is unset — it
    does NOT raise here (the fail-loud SystemExit lives in ``session_vault`` at Pg
    construction, not in this read). In a dev tier the dev JWT secret is the
    fallback base. The base is domain-separated via HMAC so the derived ws-ticket
    key is distinct from any other use of the same secret."""
    base = get_vault_key() or ""
    if not base:
        base = JWT_DEV_SECRET or ""
    if not base:
        return None
    return hmac.new(base.encode(), _TICKET_KEY_LABEL, hashlib.sha256).digest()


def mint_ws_ticket(principal: Principal, *, scope: str) -> str:
    """Mint a short-lived, ``scope``-bound signed ticket for ``principal``.

    Raises :class:`WsTicketUnavailable` when no signing key can be derived (so the
    caller degrades to the JWT path). Returns the full wire ticket
    ``base64url(payload).base64url(sig)``. NEVER logged."""
    key = _ticket_key()
    if key is None:
        raise WsTicketUnavailable("no ws-ticket signing key available")
    now = int(time.time())
    payload = {
        "v": _TICKET_VERSION,
        "sub": principal.username,
        "kind": principal.kind,
        "tenant": principal.tenant_id,
        "roles": list(principal.roles or []),
        "email": principal.email,
        "name": principal.name,
        "groups": list(principal.groups or []),
        "worker_id": principal.worker_id,
        "scope": scope,
        "iat": now,
        "exp": now + TICKET_TTL_SECONDS,
    }
    body = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    sig = hmac.new(key, body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64url_encode(sig)}"


def verify_ws_ticket(ticket: str | None, *, scope: str) -> Principal | None:
    """Verify a ticket for ``scope`` and reconstruct its :class:`Principal`.

    Returns the Principal iff the ticket is well-formed, the signature matches
    (constant-time :func:`hmac.compare_digest`), it is unexpired (``exp >= now``),
    and the embedded scope EQUALS ``scope``. Returns ``None`` for ANY failure.
    NEVER raises and NEVER logs the ticket/key — a malformed/forged/expired/
    wrong-scope ticket is simply an anonymous miss."""
    key = _ticket_key()
    if key is None or not ticket:
        return None
    body, sep, sig_part = ticket.partition(".")
    if not sep or not body or not sig_part:
        return None
    try:
        expected = hmac.new(key, body.encode("ascii"), hashlib.sha256).digest()
        got = _b64url_decode(sig_part)
    except Exception:  # noqa: BLE001 - malformed base64/ascii → miss, never raise
        return None
    if not hmac.compare_digest(expected, got):
        return None
    try:
        payload = json.loads(_b64url_decode(body))
    except Exception:  # noqa: BLE001 - malformed payload → miss
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("v") != _TICKET_VERSION or payload.get("scope") != scope:
        return None
    try:
        exp = int(payload.get("exp", 0))
    except (TypeError, ValueError):
        return None
    if exp < int(time.time()):
        return None
    try:
        return Principal(
            username=payload.get("sub", "unknown"),
            email=payload.get("email", "") or "",
            name=payload.get("name", "") or "",
            roles=list(payload.get("roles") or []),
            groups=list(payload.get("groups") or []),
            kind=payload.get("kind", "human") or "human",
            worker_id=payload.get("worker_id"),
            tenant_id=payload.get("tenant"),
        )
    except Exception:  # noqa: BLE001 - a validly-signed but type-malformed field
        # (e.g. roles/groups not a list) must be a clean miss, never a raise: honor
        # the "NEVER raises" contract so the fail-closed 4001 path can't be perturbed.
        # Only reachable via the known-constant dev-secret tier (prod base is secret).
        return None


def resolve_ws_principal(*, ticket: str | None, token: str | None, scope: str,
                         jwt_authenticate) -> "Principal":
    """Ticket-preferred WebSocket authentication (TD-0148) — the ONE resolver shared by
    every ticket-enabled WS handler.

    A present ``ticket`` MUST verify to ``scope`` (else raise → the caller closes 4001);
    with no ticket, fall back to the legacy JWT via ``jwt_authenticate(token,
    allowed_roles=())``. Additive / non-breaking: the JWT path is unchanged, and the
    caller's permission gate + close-code structure stay exactly as before."""
    if ticket:
        principal = verify_ws_ticket(ticket, scope=scope)
        if principal is None:
            raise ValueError("invalid ws ticket")
        return principal
    return jwt_authenticate(token, allowed_roles=())
