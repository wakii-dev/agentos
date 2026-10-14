"""Real-portal session-liveness reconcile — typed outcomes + legacy adapter.

Closes the gap where the ``sessions`` DB TTL said *active* but the portal had already
killed the session — a run then dispatched and died deep in recording replay
(``recording replay failed: Selector not found`` on what was actually a login page).
``session_gate.check_liveness`` (metadata only) cannot see a portal-side invalidation;
this module resolves the ONE typed producer (``session_outcome``) so "alive" here means
"verified replayable", and writes the correct status back.

Two entry points:

* :func:`probe_outcomes` — the typed producer for a set of keys
  (``{session_key: ProbeOutcome}``). Every key gets an outcome; ``unknown`` is a real
  status that blocks, never a silent "assume alive".
* :func:`probe_liveness` — LEGACY adapter. It returns only the POSITIVE-dead rows in the
  historical ``[{session_key, reason, owner}]`` shape and therefore degrades to "not dead"
  for unknown/unprobeable. MR394 package 2B operation 3 migrated every PRODUCTION consumer
  (``routes_sessions_probe`` and the run/scheduled/trial gates via
  ``session_run_gate``) to :func:`probe_outcomes`, so this adapter now has NO production
  caller — only its own tests. Do not add one: a guard test
  (``test_session_run_gate_contract.py``) fails if a production module imports it.
"""
from __future__ import annotations

import logging
from typing import Any

from .session_probe_types import ProbeOutcome, ProbeReason, ProbeStatus

logger = logging.getLogger("agentops.runtime.session_reconcile")

# Typed dead reason → the legacy reason string the pre-typed consumers expect. Only
# positive-dead reasons appear here; unknown never enters the legacy list.
_LEGACY_DEAD_REASON = {
    ProbeReason.REVOKED: "revoked",
    ProbeReason.EXPIRED: "expired",
    # A portal login bounce was historically reported as "expired" (the status the
    # write-back sets), so the FE/alert wording is unchanged.
    ProbeReason.AUTH_REQUIRED: "expired",
}


async def probe_outcomes(
    vault: Any, keys, *, tenant_id: str | None = None, browser: Any = None,
) -> dict[str, ProbeOutcome]:
    """Typed producer: ``{session_key: ProbeOutcome}`` for every requested key."""
    from .session_outcome import probe_session_outcomes

    return await probe_session_outcomes(vault, keys, tenant_id=tenant_id, browser=browser)


async def probe_liveness(
    vault: Any, keys, *, tenant_id: str | None = None, browser: Any = None,
) -> list[dict]:
    """LEGACY: probe each key and return only the POSITIVE-dead rows
    ``[{session_key, reason, owner}]``; dead rows are marked ``expired`` by the producer.

    Unknown/unprobeable keys are omitted (metadata errors, pool outage, navigation
    failure, cap exhaustion) so this function behaves exactly as it did before the typed
    contract. Use :func:`probe_outcomes` for new code — it exposes the unknown status
    that must also block a run.
    """
    outcomes = await probe_outcomes(vault, keys, tenant_id=tenant_id, browser=browser)
    dead: list[dict] = []
    for key in sorted(outcomes):
        outcome = outcomes[key]
        if outcome.status is not ProbeStatus.DEAD:
            continue
        legacy_reason = _LEGACY_DEAD_REASON.get(outcome.reason, "expired")
        logger.info(
            "session %s probed DEAD (%s/%s) → legacy reason %s",
            key, outcome.reason.value, outcome.evidence_kind.value, legacy_reason,
        )
        dead.append({
            "session_key": key,
            "reason": legacy_reason,
            "owner": session_owner(vault, key, tenant_id),
        })
    return dead


def session_owner(vault: Any, key: str, tenant_id: str | None) -> str | None:
    """Session owner for the alert/UI row (the ONE owner-enrichment reader).

    A metadata read failure yields ``None`` — the dead verdict itself is already
    decided and must not be lost."""
    try:
        meta = vault.read_meta(key, tenant_id=tenant_id) or {}
    except Exception as exc:  # noqa: BLE001 - enrichment only, never changes the verdict
        logger.debug("owner lookup failed for %s: %s", key, exc)
        return None
    return meta.get("actor")


async def reconcile_all(vault: Any, *, tenant_id: str | None = None) -> dict:
    """Probe EVERY non-revoked, not-already-expired session that has a target_url
    (optionally tenant-scoped) and write correct status. For a manual / periodic
    reconcile that keeps the sessions table honest. Returns a summary that now also
    reports the UNKNOWN count — a growing unknown count means the harness cannot verify
    sessions and is exactly the signal that used to be invisible behind fail-open."""
    rows = vault.list_sessions(tenant_id=tenant_id, is_admin=True)
    keys = [r["key"] for r in rows
            if r.get("target_url") and r.get("status") not in ("revoked", "expired")]
    outcomes = await probe_outcomes(vault, keys, tenant_id=tenant_id)
    dead = [
        {"session_key": k, "reason": _LEGACY_DEAD_REASON.get(o.reason, "expired"),
         "owner": session_owner(vault, k, tenant_id)}
        for k, o in sorted(outcomes.items()) if o.status is ProbeStatus.DEAD
    ]
    unknown = sorted(k for k, o in outcomes.items() if o.status is ProbeStatus.UNKNOWN)
    return {
        "probed": len(keys),
        "marked_expired": len(dead),
        "dead": dead,
        "unknown": unknown,
    }


__all__ = ["probe_liveness", "probe_outcomes", "reconcile_all", "session_owner"]
