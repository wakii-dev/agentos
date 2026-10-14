"""Personal (self) settings API — root-mounted ``/me/...`` routes.

Closes a FE→missing-backend dead wiring: the personal ``/settings`` page already
calls ``PUT /me/notifications/channels`` to save the user's notification-channel
toggles, and needs a ``GET`` to load them. These are SELF prefs, so they gate any
authenticated user (``current_principal``), NOT an admin permission, and are keyed
by the caller's own identity (``Principal.username``).

This router is deliberately SEPARATE from ``routes_notification`` (which has
``prefix="/notifications"``) so the final paths are exactly
``GET/PUT /me/notifications/channels`` — root-mounted, no prefix.

TRUTH-IN-SETTINGS: the GET response also reports the platform's REAL delivery
channel — FPT Chat — with its org-level enabled/configured status (resolved for
the caller's tenant). The four user-pref booleans are personal opt-ins; FPT Chat
is an org integration the user cannot toggle here, so the UI renders it read-only
and honestly (enabled vs configured), instead of inventing "coming soon" channels.

``GET /me/identity`` exposes the identity provider (Keycloak / dev) and the real
account-console URL so the Security panel can link the user to where MFA / SSO /
active-sessions are actually managed — rather than fabricating those statuses.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StrictBool

from .auth import Principal, current_principal
from ..runtime import user_notification_prefs_store as prefs_store

router = APIRouter(tags=["me"])


def _get_store():
    from .app import get_store
    return get_store()


class NotificationChannels(BaseModel):
    # StrictBool: honour the locked contract ("…booleans") — a non-boolean JSON
    # value (1, "true", null) is rejected with 422 rather than silently coerced,
    # so a malformed client cannot persist an ambiguous toggle.
    in_app: StrictBool
    email: StrictBool
    teams: StrictBool
    zalo: StrictBool


def _fptchat_status(p: Principal) -> dict:
    """Org-level FPT Chat channel status for this caller (the REAL channel).

    ``enabled`` resolves the per-tenant ``integrations.fptchat_enabled`` override
    (falling back to env → Settings); ``configured`` reports whether the bot token
    needed to actually deliver is present. This is the truth the settings page
    surfaces — NOT a user-toggleable pref. Fail-safe: any resolution fault →
    enabled/configured False (the panel still renders, honestly off)."""
    try:
        from .config import fptchat_configured, fptchat_enabled
        return {
            "enabled": bool(fptchat_enabled(tenant_id=getattr(p, "tenant_id", None))),
            "configured": bool(fptchat_configured()),
        }
    except Exception:  # noqa: BLE001 - never let a config fault break settings load
        return {"enabled": False, "configured": False}


@router.get("/me/notifications/channels")
def get_notification_channels(
    p: Principal = Depends(current_principal),
) -> dict:
    """Return the current user's saved channel prefs + the real FPT Chat status.

    Read is fail-safe: a store fault degrades to defaults inside the store helper,
    so the personal settings page always loads. ``fptchat`` is appended so the UI
    can show the platform's actual delivery channel truthfully (org-level, read-
    only) alongside the user's personal in_app/email opt-ins."""
    prefs = prefs_store.get_prefs(_get_store(), p.username)
    return {**prefs, "fptchat": _fptchat_status(p)}


@router.put("/me/notifications/channels")
def set_notification_channels(
    body: NotificationChannels,
    p: Principal = Depends(current_principal),
) -> dict:
    """Persist the current user's channel prefs. Store unavailable → 503."""
    try:
        prefs_store.set_prefs(_get_store(), p.username, body.model_dump())
    except Exception as exc:  # noqa: BLE001 - surface a store fault as 503, never a silent OK
        raise HTTPException(
            503, {"error": "PREFS_STORE_UNAVAILABLE", "message": str(exc)})
    return {"ok": True}


@router.get("/me/identity")
def get_identity(
    p: Principal = Depends(current_principal),  # noqa: ARG001 - auth gate only
) -> dict:
    """Report the identity provider + its account-console URL (TRUTH, not dummy).

    The platform delegates authentication to Keycloak; MFA enforcement, SSO and
    active sessions/devices live there and are NOT exposed by any AgentOps API.
    Rather than fabricate those statuses, the Security panel links here. In dev-
    auth mode there is no external IdP, so ``provider="dev"`` and there is no
    account URL — the UI then states the honest "not available" case."""
    from .config import DEV_AUTH, KEYCLOAK_ISSUER

    if DEV_AUTH:
        return {"provider": "dev", "account_url": None}
    issuer = (KEYCLOAK_ISSUER or "").rstrip("/")
    return {
        "provider": "keycloak",
        # Keycloak's self-service account console lives at <realm-issuer>/account.
        "account_url": f"{issuer}/account" if issuer else None,
    }
