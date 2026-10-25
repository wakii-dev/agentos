"""``/devices/site-grants`` — the websites a person lets their own machines READ.

Spec ``docs/specs/cowork-sheet-row-enrich.html`` H9 (OQ-8 / OQ-11). Harness component
(rules §0): **Governance** (consent per person × site) + **Security** (it only takes
effect as a statement the server signs into the machine's policy pack).

Reading a page in the person's own Chrome is allowed on an origin of the tenant's
``portal_catalog`` or on one THIS person granted here. The grant is per person, never
per machine: every active machine of the caller has its pack re-signed after a change,
through the one publisher, exactly as ``PUT /devices/{id}/grants`` does for folders
(``enrolment.republish_owner_packs``). The pack reaches a machine on its next
``hello`` — said in the response as ``applies_on_reconnect``.

* ``GET    /devices/site-grants``            — the caller's live grants.
* ``POST   /devices/site-grants {origin}``   — grant (idempotent: the same site twice is
  one grant, ``created: false``, no re-sign).
* ``DELETE /devices/site-grants/{grant_id}`` — revoke (soft; twice is a no-op).

Own grants only (``devices.link``, the device-owner permission): another person's
grant is a 404, never a 403. No ``/api`` prefix (rules §5.6); the static path sorts
ahead of ``/devices/{device_id}`` (``_app_bootstrap.sort_routes_static_first``).
Audit rows carry ids and origins only.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Iterator

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from ..runtime.devices import enrolment as enrolment_module, site_grants
from ._device_permissions import DEVICES_LINK
from ._devices_shapes import STATUS_BY_REASON, audit, device_errors
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_device_site_grants")

router = APIRouter(tags=["devices"])

#: What a grant looks like to a client — a whitelist (``tenant_id`` / ``user_sub``
#: never travel: the caller already knows who they are).
GRANT_FIELDS: tuple[str, ...] = ("grant_id", "origin", "scope", "granted_at", "revoked_at")


class SiteGrantBody(BaseModel):
    """One website, as the person typed or the host proposed it."""

    model_config = ConfigDict(extra="forbid")

    origin: str = Field(min_length=1, max_length=site_grants.MAX_ORIGIN_INPUT)


def _get_store() -> Any:
    from .app import get_store as _get_store_impl

    return _get_store_impl()


def _view(row: dict) -> dict:
    return {field: row.get(field) for field in GRANT_FIELDS}


@contextmanager
def _grant_errors() -> Iterator[None]:
    """Site-grant refusals on the same error map as the rest of ``/devices``."""
    try:
        yield
    except site_grants.SiteGrantError as exc:
        raise HTTPException(STATUS_BY_REASON.get(exc.reason, 400), str(exc)) from exc


@router.get("/devices/site-grants")
async def list_site_grants(
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """The caller's live read grants, oldest first."""
    store = _get_store()
    with store._conn() as connection:
        rows = site_grants.list_active(store, connection, tenant_id=tenant_of(p),
                                       user_sub=p.username)
    return {"items": [_view(r) for r in rows]}


@router.post("/devices/site-grants", status_code=201)
async def create_site_grant(
    body: SiteGrantBody,
    response: Response,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """Let the caller's machines read ``origin``. 201 when new, 200 when it existed."""
    tenant_id, user_sub = tenant_of(p), p.username
    store = _get_store()
    with _grant_errors(), device_errors(), store._conn() as connection:
        row = site_grants.grant(store, connection, tenant_id=tenant_id,
                                user_sub=user_sub, origin=body.origin)
        versions: dict[str, int] = {}
        if row["created"]:
            versions = enrolment_module.republish_owner_packs(
                store, connection, tenant_id=tenant_id, user_sub=user_sub)
            audit(store, connection, actor=f"user:{user_sub}",
                  event_type="device.site_grant.granted", tenant_id=tenant_id,
                  payload={"grant_id": row["grant_id"], "origin": row["origin"],
                           "scope": row["scope"], "policy_versions": versions})
    if not row["created"]:
        response.status_code = 200
    logger.info("site grant create grant=%s created=%s machines=%d", row["grant_id"],
                row["created"], len(versions))
    return {"grant": _view(row), "created": bool(row["created"]),
            "policy_versions": versions, "applies_on_reconnect": True}


@router.delete("/devices/site-grants/{grant_id}")
async def revoke_site_grant(
    grant_id: str,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """Take a read grant back. Someone else's (or an unknown id) is a 404."""
    tenant_id, user_sub = tenant_of(p), p.username
    store = _get_store()
    with _grant_errors(), device_errors(), store._conn() as connection:
        row = site_grants.revoke(store, connection, tenant_id=tenant_id,
                                 user_sub=user_sub, grant_id=grant_id)
        versions: dict[str, int] = {}
        if row["changed"]:
            versions = enrolment_module.republish_owner_packs(
                store, connection, tenant_id=tenant_id, user_sub=user_sub)
            audit(store, connection, actor=f"user:{user_sub}",
                  event_type="device.site_grant.revoked", tenant_id=tenant_id,
                  payload={"grant_id": row["grant_id"], "origin": row["origin"],
                           "policy_versions": versions})
    logger.info("site grant revoke grant=%s changed=%s machines=%d", grant_id,
                row["changed"], len(versions))
    return {"grant": _view(row), "changed": bool(row["changed"]),
            "policy_versions": versions, "applies_on_reconnect": True}


__all__ = ["GRANT_FIELDS", "router"]
