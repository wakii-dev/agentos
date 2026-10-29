"""Re-sign a machine's policy pack before it expires (spec edge-policy-pack-renewal).

Harness component (rules §0): **Governance** (the rules a machine enforces stay in
force) + **Security** (the signature, and the fail-closed host).

Why this exists
---------------
:func:`policy_pack.publish` signs a pack once, valid for
``AGENTOS_EDGE_POLICY_TTL_HOURS`` (24 h by default). The Cowork host has no grace
period — an expired pack denies every job (``policy_invalid:expired``) — and
until this module nothing ever signed the pack again. Every machine stopped
working one TTL after it was linked.

When, and why then
------------------
At hand-out time: the gateway's ``hello`` lookup and its presence heartbeat
(``services/api/_devices_internal.py``). That is the one moment the server knows
"this machine needs a pack now", so no scheduler or worker is needed, and a
machine that was offline gets a fresh pack the moment it says ``hello``. A pack
with less than ``RENEW_FRACTION`` of the TTL left is re-signed; every other beat
costs one timestamp comparison.

What a renewal changes, and what it must not
--------------------------------------------
Only ``policy_version`` (``MAX + 1`` for the scope — the host rejects a lower
version as Rollback and the same version with different bytes as Equivocation),
``issued_at``, ``expires_at`` and ``signature``. Every other member is copied
byte for byte. It deliberately does NOT call :func:`policy_pack.publish`, which
rebuilds a pack from capabilities, origins and grants: that would turn "extend"
into "re-issue" and could silently change the rules (R-2).

Concurrency
-----------
Several api replicas serve heartbeats, and a user- or tenant-scoped pack is
shared by many machines, so two requests can find the same pack stale at once.
:func:`renew_scope` takes a transaction-scoped advisory lock on the scope, re-reads
the active row under it, and renews only if it is still stale — the loser of the
race finds the winner's pack and returns it (R-3).

Failure
-------
A renewal that fails (signing key, DB) is rolled back to a SAVEPOINT, counted
(``agentos_edge_policy_renewed_total{outcome="error"}``), logged, and the pack in
force is returned exactly as before this module existed (R-5). Never ``None`` for
a machine that holds a pack, never a pack of our own invention.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import psycopg

from . import config as device_config
from . import metrics as device_metrics
from . import policy_pack as policy_module

logger = logging.getLogger("agentos.runtime.devices.policy_renewal")

#: Re-sign once less than this fraction of the TTL is left (B 2026-10-29, OQ-1).
#: ½ means a machine offline for up to half a TTL (12 h at the default 24 h) still
#: holds a valid pack when it comes back, while a connected machine causes about
#: one write per scope every half TTL.
RENEW_FRACTION = 0.5


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    """The pack's timestamp form — the exact shape :func:`policy_pack.build_pack` writes."""
    return moment.isoformat().replace("+00:00", "Z")


def needs_renewal(pack: dict, *, now: datetime) -> bool:
    """Is less than ``RENEW_FRACTION`` of the current TTL left on ``pack``?

    An ``expires_at`` that cannot be read counts as stale: the host would refuse
    that pack anyway, and re-signing it (body unchanged) is the resolvable
    direction, where keeping it is a machine that silently stops.
    """
    try:
        expires = datetime.fromisoformat(str(pack.get("expires_at")).replace("Z", "+00:00"))
    except ValueError:
        return True
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    threshold = timedelta(hours=device_config.policy_ttl_hours()) * RENEW_FRACTION
    return expires - now < threshold


def renew_scope(
    store: Any, connection: Any, *, tenant_id: str, scope_kind: str,
    scope_ref: str, now: datetime | None = None,
) -> dict | None:
    """Re-sign the active pack of ONE scope if it is still stale. Returns the pack in force.

    Caller's transaction. The advisory lock is held until that transaction ends,
    so concurrent callers on the same scope run this body one at a time; the
    re-read under the lock is what makes the second one a no-op. ``None`` only
    when the scope has no active, readable pack (retired meanwhile) — nothing is
    created in that case: a retired pack is never handed out again (R-4).
    """
    moment = (now or _utc_now()).astimezone(timezone.utc).replace(microsecond=0)
    # The same lock publish and retire take (policy_pack._lock_scope): a grant
    # change or a revoke can never interleave with this read-copy-write.
    policy_module._lock_scope(store, connection, tenant_id=tenant_id,
                              scope_kind=scope_kind, scope_ref=scope_ref)
    current = policy_module.scope_pack(store, connection, tenant_id=tenant_id,
                                       scope_kind=scope_kind, scope_ref=scope_ref)
    if current is None or not needs_renewal(current, now=moment):
        return current

    version = policy_module._next_version(store, connection, tenant_id=tenant_id,
                                          scope_kind=scope_kind, scope_ref=scope_ref)
    body = {k: v for k, v in current.items() if k != "signature"}
    body.update({
        "policy_version": version,
        "issued_at": _iso(moment),
        "expires_at": _iso(moment + timedelta(hours=device_config.policy_ttl_hours())),
    })
    signed = policy_module.sign_pack(body)
    policy_module._store_signed(store, connection, tenant_id=tenant_id,
                                scope_kind=scope_kind, scope_ref=scope_ref,
                                signed=signed, created_by="renewal")
    device_metrics.record_policy_renewal(scope_kind, "renewed")
    logger.info("policy pack renewed scope=%s/%s version=%s->%s", scope_kind, scope_ref,
                current.get("policy_version"), version)
    return signed


def fresh_pack(
    store: Any, connection: Any, *, tenant_id: str, device_id: str,
    user_sub: str | None, now: datetime | None = None,
) -> dict | None:
    """The pack in force for one machine, re-signed first if it is close to expiry.

    Same answer as :func:`policy_pack.active_pack` (same device → user → tenant
    walk, :func:`policy_pack.in_force`), except that a stale pack is renewed
    before it is returned. The caller has already decided the machine is entitled
    to a pack (active, credential not denylisted); this function does not re-check.
    """
    found = policy_module.in_force(store, connection, tenant_id=tenant_id,
                                   device_id=device_id, user_sub=user_sub)
    if found is None:
        return None
    scope_kind, scope_ref, pack = found
    moment = now or _utc_now()
    if pack is None or not needs_renewal(pack, now=moment):
        return pack
    try:
        # A SAVEPOINT, so a failed renewal leaves the caller's transaction usable
        # and the current pack can still be handed out.
        with connection.transaction():
            renewed = renew_scope(store, connection, tenant_id=tenant_id,
                                  scope_kind=scope_kind, scope_ref=scope_ref, now=moment)
    except (RuntimeError, ValueError, psycopg.Error):
        # RuntimeError covers the signing path (DeviceCredentialError,
        # EdgeConfigError, DevicePolicyError); psycopg.Error the DB. Anything else
        # is a bug and propagates.
        device_metrics.record_policy_renewal(scope_kind, "error")
        logger.warning("policy pack renewal failed scope=%s/%s device=%s — handing out "
                       "the current pack", scope_kind, scope_ref, device_id, exc_info=True)
        return pack
    # Retired while we waited for the lock: say what is in force now, never the
    # pack we read before it was retired.
    return renewed if renewed is not None else policy_module.active_pack(
        store, connection, tenant_id=tenant_id, device_id=device_id, user_sub=user_sub)


__all__ = ["RENEW_FRACTION", "fresh_pack", "needs_renewal", "renew_scope"]
