"""``/devices`` — pair, link, list, patch a user's own machine (spec O-1, O-6).

No ``/api`` prefix on the decorators: the ingress rewrites ``/api(/|$)(.*)`` to
``/$2``, so a route declared ``/devices`` is reached at ``/api/devices`` from
outside and declaring ``/api/devices`` here would make it unreachable
(rules §5.6).

**The published contract is the shape.**
``contracts/openapi/agentos-core.yaml`` declares this surface —
``POST /devices/pairings``, ``POST /devices/enroll``, ``GET /devices``,
``GET /devices/{id}``, ``PATCH /devices/{id}`` — and the Cowork host is already
written against it (``apps/cowork/src-tauri/src/device.rs``). The bodies and the
response projections live in ``_devices_shapes.py``; this module is the
behaviour.

Every route is **default-DENY**: each resolves a named permission through the
RBAC matrix (``devices.link`` for your own machine, ``devices.manage`` for
somebody else's — IT only, ADR-0066 §2). Authentication alone is never enough,
and ownership is enforced a second time inside the handler by scoping the query
to the caller's ``user_sub``: a permission says "may link machines", not "may
link *this* machine".

The data layer is `services/runtime/devices` — the one owner of the ``edge_*``
tables. This module holds no SQL (the one audit insert goes through the shared
helper); it maps HTTP to that package and back, so the routing rule ("a job only
ever goes to the machine of the person who started the shift") cannot be
re-stated differently here.

The gateway-facing half of this surface lives in ``_devices_internal.py`` and is
mounted below, so one ``include_router`` wires both.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from ..runtime import devices
from ..runtime.devices import (
    enrolment as enrolment_module,
    jobs as jobs_module,
    pairings as pairings_module,
    policy_pack as policy_module,
)
from ._device_permissions import DEVICES_LINK, DEVICES_MANAGE
from ._devices_internal import router as _internal_router
from ._devices_shapes import (
    PAGE_DEFAULT, PAGE_MAX, DeviceEnrollBody, DevicePairingCreateBody,
    DevicePatchBody, audit, decode_cursor, device_errors, device_view,
    page_cursor,
)
from .routes_device_folders import router as _folders_router
from .routes_device_grants import router as _grants_router
from .routes_device_probes import router as _probes_router
from .routes_device_site_grants import router as _site_grants_router
from .routes_device_recordings import router as _recordings_router
from .routes_device_test_replays import router as _test_replays_router
from .routes_device_write_confirmations import router as _write_confirmations_router
from .auth import Principal, current_principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_devices")

router = APIRouter(tags=["devices"])


def get_store() -> Any:
    from .app import get_store as _get_store
    return _get_store()


def _actor(p: Principal) -> tuple[str, str]:
    """``(tenant_id, user_sub)``. ``tenant_of`` is fail-closed: a token with no
    chain claim is a 403, never a guess, so a machine cannot be linked into the
    wrong tenant."""
    return tenant_of(p), p.username


def _may_manage(p: Principal) -> bool:
    """Does this identity hold ``devices.manage``?

    Resolved through the ONE evaluator the ``require_permission`` dependency uses,
    so the tenant-wide view and the dependency can never disagree about who IT is.
    """
    from .authz_evaluator import authorize

    return bool(authorize(p, DEVICES_MANAGE, _telemetry=False).allow)


# ── Pair + enrol ─────────────────────────────────────────────────────────────

@router.post("/devices/pairings", status_code=201)
async def create_device_pairing(
    body: DevicePairingCreateBody,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """Issue a single-use, ten-minute pairing deep link (ADR-0066 §3).

    The plaintext token exists only in the returned ``deep_link``; the database
    keeps nothing but its ``sha256``, so a database read cannot replay a pairing.
    """
    tenant_id, user_sub = _actor(p)
    store = get_store()
    with device_errors(), store._conn() as connection:
        pairing = pairings_module.issue(
            store, connection, tenant_id=tenant_id, user_sub=user_sub,
            display_name=body.display_name, requested_caps=body.requested_caps)
        audit(store, connection, actor=f"user:{user_sub}",
              event_type="device.pairing.issued", tenant_id=tenant_id,
              payload={"pairing_id": pairing["pairing_id"],
                       "display_name": pairing["display_name"],
                       "requested_caps": pairing.get("requested_caps")})
    # `DevicePairing` is additionalProperties:false — and the token must not be
    # echoed outside the link, so this projection is also a security boundary.
    return {"pairing_id": pairing["pairing_id"],
            "deep_link": pairing["deep_link"],
            "expires_at": pairing["expires_at"]}


@router.post("/devices/enroll", status_code=201)
async def enroll_device(
    body: DeviceEnrollBody,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """Redeem a pairing token and register the machine's key. 201.

    The owner is the **verified identity of the caller** — there is no input for
    it. The response carries the machine's EdDSA credential, where to dial, and
    the public key that verifies a policy pack: everything the host needs and
    nothing else (``DeviceEnrollResponse``).
    """
    tenant_id, user_sub = _actor(p)
    store = get_store()
    with device_errors(), store._conn() as connection:
        result = enrolment_module.enrol_with_pairing(
            store, connection, tenant_id=tenant_id, user_sub=user_sub,
            pairing_token=body.pairing_token,
            pubkey_ed25519=body.pubkey_ed25519, proof=body.proof,
            os_info=body.os_info)
        device = result.pop("_device")
        audit(store, connection, actor=f"user:{user_sub}",
              event_type="device.enrolled", tenant_id=tenant_id,
              payload={"device_id": device["device_id"],
                       "pubkey_fp": device["pubkey_fp"],
                       "credential_kid": result["credential_kid"],
                       "capabilities": device.get("capabilities"),
                       "os_info": device.get("os_info")})
    return result


# ── Read ─────────────────────────────────────────────────────────────────────

@router.get("/devices")
async def list_my_devices(
    scope: str = Query(default="mine", pattern="^(mine|tenant)$"),
    user_sub: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None, max_length=32),
    include_revoked: bool = Query(default=False),
    limit: int = Query(default=PAGE_DEFAULT, ge=1, le=PAGE_MAX),
    cursor: str | None = Query(default=None, max_length=64),
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """The caller's machines as a ``DevicePage``; ``scope=tenant`` is the IT view.

    Four filters, and every one of them is declared in
    ``contracts/openapi/agentos-core.yaml`` — a query parameter a client can send
    and this handler ignores is worse than one that does not exist, because the
    answer then looks right (handoff `v3-stage2-review-device.md`, finding P1-3:
    ``status`` and ``user_sub`` were published and silently dropped, so an IT
    caller filtering by ``user_sub`` was quietly served their own machines).

    * ``user_sub`` — one named person's machines. Requires ``devices.manage``,
      because that is "somebody else's laptop" by definition.
    * ``scope=tenant`` — the whole roster. Also ``devices.manage``, and a 403
      rather than a silent narrowing to "mine": an IT user would otherwise
      believe the tenant had no other machines.
    * ``status`` — the contract's ``DeviceStatus``. Exact, and it overrides the
      revoked exclusion, so ``?status=revoked`` answers the question that was
      asked. An unknown value is a 400, not an empty page.
    * ``include_revoked`` — the shorthand for "show retired ones too" when no
      explicit ``status`` is given.

    The cursor is keyset, not an offset: ``created_at`` of the last row on the
    page. It leaks nothing (that value is already in the body) and it cannot
    skip or repeat a row when a machine is linked mid-page, which an offset can.
    """
    tenant_id, caller = _actor(p)
    requested_owner = (user_sub or "").strip() or None
    owner: str | None = caller
    if requested_owner is not None or scope == "tenant":
        if not _may_manage(p):
            raise HTTPException(
                403, "Chỉ IT (devices.manage) xem được máy của người khác.")
        # An explicit `user_sub` narrows the IT view to that person; `tenant`
        # with no name is the whole roster.
        owner = requested_owner
    store = get_store()
    with device_errors(), store._conn() as connection:
        # One row more than asked for: that extra row IS the `has_more` answer,
        # so the page does not need a second COUNT query that could disagree
        # with it under concurrent linking.
        rows = devices.list_devices(
            store, connection, tenant_id=tenant_id, user_sub=owner,
            include_revoked=include_revoked, status=status, limit=limit + 1,
            cursor=decode_cursor(cursor))
    has_more = len(rows) > limit
    page = rows[:limit]
    return {"items": [device_view(r) for r in page],
            "next_cursor": page_cursor(page) if has_more else None,
            "has_more": has_more}


@router.get("/devices/{device_id}")
async def get_my_device(
    device_id: str,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """One machine. Someone else's machine is a 404 unless the caller is IT."""
    tenant_id, user_sub = _actor(p)
    owner = None if _may_manage(p) else user_sub
    store = get_store()
    with device_errors(), store._conn() as connection:
        return device_view(devices.get_device(
            store, connection, device_id=device_id, tenant_id=tenant_id,
            user_sub=owner))


# ── Patch: revoke / rename / capabilities ────────────────────────────────────

@router.patch("/devices/{device_id}")
async def update_device(
    device_id: str,
    body: DevicePatchBody,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """Revoke a machine, rename it, or change its approved capabilities.

    ``status="revoked"`` retires the machine **and** stops its undelivered work,
    denies its credential and retires its policy — one transaction, because a
    machine that is revoked but still has queued work is exactly the window a
    stolen laptop would use. The Edge Gateway closes the socket within 5 s: it
    re-reads the machine's status on every presence beat, and the row is already
    ``revoked`` when this returns.

    Your own machine needs only ``devices.link``; someone else's additionally
    needs ``devices.manage``.
    """
    tenant_id, user_sub = _actor(p)
    manage = _may_manage(p)
    store = get_store()
    with device_errors(), store._conn() as connection:
        if body.status == "revoked":
            device = devices.revoke(
                store, connection, tenant_id=tenant_id, device_id=device_id,
                actor_sub=user_sub, reason=body.reason or "",
                allow_other_owner=manage)
            audit(store, connection, actor=f"user:{user_sub}",
                  event_type="device.revoked", tenant_id=tenant_id,
                  payload={"device_id": device_id,
                           "reason": (body.reason or "")[:512],
                           "cancelled_jobs": device.get("cancelled_jobs", 0)})
            logger.info("device revoke device=%s actor=%s jobs=%s", device_id,
                        user_sub, device.get("cancelled_jobs"))
            return device_view(device)

        if body.display_name is None and body.capabilities is None:
            raise HTTPException(
                400, "Không có gì để cập nhật: cần `display_name`, "
                     "`capabilities` hoặc `status`.")
        device = devices.update_device(
            store, connection, tenant_id=tenant_id, device_id=device_id,
            actor_sub=user_sub, display_name=body.display_name,
            capabilities=body.capabilities, allow_other_owner=manage)
        audit(store, connection, actor=f"user:{user_sub}",
              event_type="device.updated", tenant_id=tenant_id,
              payload={"device_id": device_id,
                       "display_name": device["display_name"],
                       "capabilities": device.get("capabilities")})
        if body.capabilities is not None:
            # The capability set is the machine's authorisation surface, so a
            # change has to reach the machine as signed policy, not just as a
            # row it never sees.
            policy_module.publish(
                store, connection, tenant_id=tenant_id,
                scope_kind=policy_module.SCOPE_DEVICE, scope_ref=device_id,
                capabilities=device.get("capabilities"),
                user_sub=device["user_sub"], device_id=device_id,
                origins=enrolment_module.tenant_origins(
                    store, connection, tenant_id=tenant_id))
    return device_view(device)


# ── Waiting work (O-4) ───────────────────────────────────────────────────────

@router.post("/devices/jobs/{job_id}/retry")
async def retry_device_job(
    job_id: str,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """"I have logged in — carry on": put a waiting job back in the outbox (O-4).

    This is the resolution surface for a ``degraded`` job: the person signs in to
    the portal that asked for an OTP, or links a replacement laptop, then calls
    this. The pin to the previous machine is cleared, the deadline is still the
    deadline, and the step's activity — which is polling — picks the result up on
    its next cycle, so no completed step is re-run.

    Scoped to the job's own ``user_scope``: resuming someone else's waiting work
    is a 404, not a 403.
    """
    tenant_id, user_sub = _actor(p)
    store = get_store()
    with device_errors(), store._conn() as connection:
        job = jobs_module.requeue(
            store, connection, job_id=job_id, tenant_id=tenant_id,
            user_scope=None if _may_manage(p) else user_sub)
        audit(store, connection, actor=f"user:{user_sub}",
              event_type="device.job.requeued", tenant_id=tenant_id,
              run_id=job["run_id"],
              payload={"job_id": job_id, "step_id": job["step_id"]})
    # R-16: the transition goes on the run stream like every machine report, so the
    # OTHER door closes its sign-in box now, not at the step's next attempt.
    from ._devices_internal import publish_job_event

    publish_job_event(job)
    return jobs_module.to_wire(job)


@router.get("/devices/jobs/waiting")
async def list_waiting_jobs(
    p: Principal = Depends(current_principal),
) -> dict:
    """The caller's machine steps that are parked on them (O-4 notification).

    Authenticated-only and strictly self-scoped: it answers "what is waiting for
    *me*", which every signed-in person may ask about their own work. There is no
    tenant-wide variant here — that view belongs with the runs surface, not with
    a personal to-do list.
    """
    tenant_id, user_sub = _actor(p)
    store = get_store()
    with store._conn() as connection:
        rows = store._fetchall(
            connection,
            "SELECT job_id, run_id, step_id, kind, status, degrade_reason, "
            "device_id, timeout_at, created_at, "
            # The process by its name: Cowork asks for a folder with it (#3300).
            "(SELECT w.name FROM runs r JOIN workflows w ON w.id = r.workflow_id "
            " WHERE r.run_id = edge_jobs.run_id) AS workflow_name FROM edge_jobs "
            "WHERE tenant_id = ? AND user_scope = ? AND status = 'degraded' "
            # A run-less job (test replay / login check) is not parked work: its
            # outcome is already its evidence and `requeue` refuses it.
            "  AND run_id IS NOT NULL "
            # TD-0601: only work a person can still act on — its run is live
            # and its deadline ahead (the lifecycle rule, `jobs_transitions`).
            f"  AND timeout_at > NOW() AND {jobs_module.live_run_sql()} "
            "ORDER BY created_at DESC LIMIT 50",
            (tenant_id, user_sub))
    return {"items": [dict(r) for r in rows]}


# The gateway's internal callbacks share this router so the app wires one object.
router.include_router(_internal_router)
# Two more surfaces of the same resource, in their own modules for the route-file
# size budget (rules §6.2) and included here so ``_app_bootstrap`` still wires ONE
# router for ``/devices``: the folders a machine may touch (O-6, task DE-5) and
# the ingest for a recording made on the machine (O-2, cowork handoff IR-1).
router.include_router(_grants_router)
router.include_router(_recordings_router)
# R-13 (spec mcp-enablement): form-submit confirmations + standing approvals.
# `/devices/standing-approvals` vs `/devices/{device_id}` is settled by
# `_app_bootstrap.sort_routes_static_first`, not by the order here.
router.include_router(_write_confirmations_router)
# Spec teach-recorded-workflow-e2e R-6 / R-13: teach-time test replays and machine
# login checks (+ "open the sign-in page"). Static paths, sorted ahead of
# `/devices/{device_id}` like the routers above.
router.include_router(_test_replays_router)
router.include_router(_probes_router)
# cowork-sheet-row-enrich H9: the sites a person lets their machines read.
router.include_router(_site_grants_router)
# cowork-folder-transfer: pick a step's folder, client features, upload hosts.
router.include_router(_folders_router)

__all__ = ["router"]
