"""Request bodies, response projections and the error map for ``/devices``.

Split out of ``routes_devices.py`` for the route-file size budget (rules §6.2:
``routes_*.py`` ≤ 400 LOC), and it is a clean seam anyway: this module is the
boundary *shape*, that one is the boundary *behaviour*.

Everything here exists because the published contract
(``contracts/openapi/agentos-core.yaml``) is the authority on this surface and
the Cowork host is already written against it:

* every request body is ``extra="forbid"``, so a client cannot smuggle in a
  field the server would ignore — ``user_sub``, ``status`` and ``capabilities``
  are all server-decided;
* :func:`device_view` is a **whitelist** projection, because the contract's
  ``Device`` schema is ``additionalProperties: false``: a column added to
  ``edge_devices`` later cannot silently start travelling to a client that would
  reject the whole body (and ``tenant_id`` / ``revoked_by`` must not travel at
  all);
* :func:`device_errors` turns the runtime's typed failures into the platform's
  one error envelope, so no handler decides a status code from a message string.
"""
from __future__ import annotations

import base64
import logging
from contextlib import contextmanager
from typing import Any, Iterator

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..runtime import devices
from ..runtime.devices import (
    config as device_config,
    enrolment as enrolment_module,
    jobs as jobs_module,
    pairings as pairings_module,
)

logger = logging.getLogger("agentos.api.devices_shapes")

#: HTTP status per bounded failure category from the devices package.
STATUS_BY_REASON = {
    "invalid": 400,
    "forbidden": 403,
    "not_found": 404,
    "conflict": 409,
}

#: The fields ``components/schemas/Device`` declares. ``online`` is among them
#: since handoff IR-D2: it is **derived** server-side (``last_seen_at`` newer than
#: ``registry.PRESENCE_TTL_SECONDS``, computed in SQL by the one read path), never
#: a flag a client may set — O-1 needs "is my machine connected?" answered without
#: every reader re-implementing the freshness window from ``last_seen_at``.
DEVICE_FIELDS: tuple[str, ...] = (
    "device_id", "display_name", "user_sub", "os_info", "capabilities",
    "status", "credential_kid", "pubkey_fp", "last_seen_at", "created_at",
    "revoked_at", "revoke_reason", "online",
)

#: Devices per page. Clamped, not rejected, like every other list surface.
PAGE_DEFAULT = 50
PAGE_MAX = 200


class DevicePairingCreateBody(BaseModel):
    """``DevicePairingCreate``: the person names the machine they are about to
    link and the capabilities they want it to have."""

    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=128)
    requested_caps: list[str] | None = None


class DeviceReplacesBody(BaseModel):
    """The old key of a machine that was linked to somebody else, and a proof of it."""

    model_config = ConfigDict(extra="forbid")

    pubkey_ed25519: str = Field(min_length=32, max_length=128)
    proof: str = Field(min_length=32, max_length=256)


class DeviceEnrollBody(BaseModel):
    """``DeviceEnrollRequest``: what the Cowork host sends to redeem a pairing.

    Only the **public** key travels: the private half is minted in the OS
    keychain on the machine and never leaves it (ADR-0066 §2).
    """

    model_config = ConfigDict(extra="forbid")

    pairing_token: str = Field(min_length=1, max_length=256)
    pubkey_ed25519: str = Field(min_length=32, max_length=128)
    os_info: dict | None = None
    proof: str = Field(min_length=32, max_length=256)
    replaces: DeviceReplacesBody | None = None


class DevicePatchBody(BaseModel):
    """``DevicePatch``: revoke, rename, or change the approved capabilities.

    ``status`` only accepts ``revoked``: "un-revoking" is not a patch, it is a
    new enrolment with a new key (ADR-0066 §5 — a revocation must not be
    reversible by an edit).
    """

    model_config = ConfigDict(extra="forbid")

    status: str | None = Field(default=None, pattern="^(revoked)$")
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    capabilities: list[str] | None = None
    reason: str | None = Field(default=None, max_length=512)


@contextmanager
def device_errors() -> Iterator[None]:
    """Map the runtime's typed device failures onto the platform error envelope.

    The envelope is the existing ``{"detail": …}`` (api-contract §4) — not a new
    shape. :class:`EdgeConfigError` is deliberately a **503**, not a 500: a
    gateway URL or signing key that was never configured is a deployment that
    cannot issue credentials, and saying so lets a person fix it instead of
    reading it as a bug in the request.
    """
    try:
        yield
    except (devices.DeviceRegistryError, jobs_module.DeviceJobError,
            pairings_module.DevicePairingError,
            enrolment_module.DeviceEnrolmentError) as exc:
        raise HTTPException(
            STATUS_BY_REASON.get(getattr(exc, "reason", "invalid"), 400),
            str(exc)) from exc
    except devices.DeviceCapabilityError as exc:
        raise HTTPException(400, str(exc)) from exc
    except device_config.EdgeConfigError as exc:
        logger.error("device surface is not configured: %s", exc)
        raise HTTPException(503, str(exc)) from exc


def device_view(row: dict) -> dict:
    """Project a device row onto the published ``Device`` shape.

    ``online`` is coerced to a real boolean: the contract types it as one, and a
    write path that returns a row without the computed column (a future
    ``RETURNING`` shortcut) would otherwise ship ``null`` into a field a client
    reads as "is it connected?".
    """
    view = {field: row.get(field) for field in DEVICE_FIELDS}
    view["online"] = bool(view.get("online"))
    return view


def page_cursor(rows: list[dict]) -> str | None:
    """The keyset cursor for the next page, as an **opaque, URL-safe** token.

    The value inside is the last row's ``created_at`` — already in the response
    body, so there is nothing to protect — but it is base64url-encoded because
    an ISO timestamp contains ``+``, which a query string turns into a space. A
    client must be able to hand a cursor straight back without knowing what is
    in it; that is what "opaque" in the contract means.
    """
    if not rows:
        return None
    created = rows[-1].get("created_at")
    raw = created.isoformat() if hasattr(created, "isoformat") else str(created)
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii").rstrip("=")


def decode_cursor(value: str | None) -> str | None:
    """Unwrap a cursor from :func:`page_cursor`. Garbage is a 400, not page one.

    Silently returning the first page when a client asked for the second is how
    a paged list loses rows without anybody noticing.
    """
    if not value:
        return None
    try:
        return base64.urlsafe_b64decode(
            value + "=" * (-len(value) % 4)).decode("utf-8")
    except (ValueError, TypeError, UnicodeDecodeError) as exc:
        raise HTTPException(400, "Con trỏ phân trang không hợp lệ.") from exc


def audit(store: Any, connection: Any, *, actor: str, event_type: str,
          tenant_id: str, payload: dict, run_id: str | None = None) -> None:
    """One audit row, written **inside the caller's transaction**.

    Not ``store.audit``: that helper opens its own connection, so it would commit
    separately from the change it describes — and a revocation that is recorded
    while the revocation itself rolls back is worse than no record at all.
    """
    store._exec(
        connection,
        "INSERT INTO audit_events "
        "(run_id, actor, event_type, payload_json, created_at, tenant_id) "
        "VALUES (?,?,?,?,?,?)",
        (run_id, actor, event_type, store._json(payload), store._now(), tenant_id),
    )


__all__ = [
    "DEVICE_FIELDS",
    "PAGE_DEFAULT",
    "PAGE_MAX",
    "STATUS_BY_REASON",
    "DeviceEnrollBody",
    "DevicePairingCreateBody",
    "DevicePatchBody",
    "audit",
    "decode_cursor",
    "device_errors",
    "device_view",
    "page_cursor",
]
