"""Server-resolved session identity — the ONE writer for a session's probe policy.

Harness component: **Context** (ground the probe in persisted server state instead of
inferring it later). Every lane that creates or captures a login session resolves its
identity here, so the typed probe never has to guess:

* ``source_system`` — which portal this session belongs to;
* ``target_url``    — the URL the probe must open;
* ``success_pattern`` — an OPTIONAL validated regex that FAST-PATHS "logged in" (when
  present it is non-empty + compilable; a missing one is no longer a block — the browser
  probe's differential decides by the portal's auth-gate, see rule 2);
* ``target_source``  — provenance of the target (``catalog`` | ``explicit`` |
  ``captured``), persisted because it cannot be re-derived at probe time.

Two rules, both from the "never silent-wrong" invariant:

1. **Never persist an empty or invalid policy.** A client-supplied pattern that is blank
   or does not compile raises :class:`InvalidSessionPolicy`, which the route maps to
   ``422 VALIDATION_ERROR`` — the write is REJECTED rather than stored as ``''`` and
   silently degrading every later probe.
2. **Never invent one either.** When neither the client nor the portal catalog yields a
   pattern, nothing is written (the column stays ``NULL``). A missing pattern is no longer
   a hard block: it is a fast-path optimisation, so the probe still runs and the
   differential fallback (tier 4) decides liveness by the portal's own auth-gate. Only a
   session with no navigable target degrades to the deterministic ``unknown``/
   ``UNPROBEABLE`` outcome, resolvable by curating the portal catalog. Legacy rows written
   before this module behave identically.

The catalog is read through the vault (``get_portal``), so this stays generic: no portal
name, host or use-case appears here — a new portal is a catalog row, not a code branch.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from enum import StrEnum

from .log_redaction import redacted_cause
from .session_probe_policy import (
    InvalidSessionPolicy,
    compile_success_pattern,
    is_navigable_target,
    validate_success_pattern,
)
from .session_probe_types import TargetSource
from .session_vault_catalog import normalize_source_system

logger = logging.getLogger("agentops.runtime.session_identity")


class SessionLane(StrEnum):
    """The creation lanes that may resolve an identity.

    ``START`` — the user declares a portal (and optionally a target) up front
    (``POST /sessions/start``); a client-declared target is ``explicit``.
    ``CAPTURE`` — a live capture of that same session (manual ``/capture`` or the
    browser WebSocket): the target is inherited, so provenance is unchanged.
    ``RECORDING`` — a taught browser recording auto-captures the login it performed; the
    target is the URL the capture actually navigated, i.e. ``captured``.
    """

    START = "start"
    CAPTURE = "capture"
    RECORDING = "recording"


_LANE_TARGET_SOURCE = {
    SessionLane.START: TargetSource.EXPLICIT,
    SessionLane.CAPTURE: TargetSource.EXPLICIT,
    SessionLane.RECORDING: TargetSource.CAPTURED,
}


@dataclass(frozen=True, slots=True)
class SessionIdentity:
    """What the creation lane resolved. ``None`` fields are NOT written (COALESCE keeps
    any existing value) — absence is never persisted as an empty string."""

    source_system: str | None
    target_url: str | None
    success_pattern: str | None
    target_source: TargetSource

    def as_meta(self) -> dict:
        """The subset of a vault meta dict this identity owns."""
        meta: dict = {}
        if self.source_system:
            meta["source_system"] = self.source_system
        if self.target_url:
            meta["target_url"] = self.target_url
        if self.success_pattern:
            meta["success_pattern"] = self.success_pattern
        if self.target_url:
            # Provenance is only meaningful together with a target.
            meta["target_source"] = self.target_source.value
        return meta

    @property
    def is_probeable(self) -> bool:
        """True when the session has a navigable target the probe can open (D-3).

        A ``success_pattern`` is NO LONGER required: the pattern is a fast-path, and a
        navigable target with no pattern is still probeable — the browser probe's
        differential fallback (tier 4) decides by the portal's own auth-gate. False ⇒
        there is no navigable target, so nothing can be probed at all. This flag is a
        semantics/log signal at session-creation time; it does NOT drive the badge (the
        badge derives its 3-state readiness from ``policy_outcome`` — see D-4)."""
        return is_navigable_target(self.target_url)


def _catalog_row(vault, source_system: str | None, tenant_id: str) -> dict | None:
    """Portal catalog row for ``source_system`` IN ``tenant_id`` (``None`` when
    unknown/unavailable).

    A catalog read failure degrades to "no catalog policy" — logged, never fatal: the
    lane still creates the session. If it retains a navigable target, the differential
    probe remains authoritative without a pattern; if no target can be resolved, the
    session degrades to the resolvable ``UNPROBEABLE`` outcome instead of failing capture.

    ``tenant_id`` is required, not defaulted: the catalog became per-tenant (TD-0140)
    precisely so one tenant cannot supply another's probe target and ALIVE oracle, and a
    defaulted argument here would quietly restore that.
    """
    if not source_system:
        return None
    try:
        return vault.get_portal(source_system, tenant_id=tenant_id)
    except Exception as exc:  # noqa: BLE001 - catalog unavailable ⇒ no policy, degrade-to-resolvable
        # TD-0149: the vault read hits the DB; a psycopg error message can embed the DSN,
        # so log only the exception TYPE, never ``str(exc)``.
        logger.warning(
            "portal catalog read failed for %s (exception_type=%s)",
            source_system, redacted_cause(exc),
        )
        return None


def _catalog_pattern(row: dict | None, source_system: str | None) -> str | None:
    """Validated pattern from a catalog row, or ``None`` when the row has none/an
    invalid one (a bad catalog row must not brick session creation)."""
    if not row:
        return None
    raw = row.get("success_pattern")
    try:
        return validate_success_pattern(raw)
    except InvalidSessionPolicy:
        if raw:
            logger.warning(
                "portal catalog entry %s carries an invalid success_pattern → ignored",
                source_system,
            )
        return None


_CATALOG_UNREAD = object()


def resolve_session_identity(
    vault,
    *,
    lane: SessionLane,
    tenant_id: str,
    source_system: str | None = None,
    target_url: str | None = None,
    success_pattern: str | None = None,
    catalog_row=_CATALOG_UNREAD,
) -> SessionIdentity:
    """Resolve the identity for one creation lane.

    ``catalog_row`` lets a caller that already read the portal row pass it in, so a
    request performs exactly ONE catalog read.

    Raises :class:`InvalidSessionPolicy` when the CLIENT supplied a pattern that is
    blank or uncompilable — that is a rejected write, not a degraded session.
    """
    # TD-0078: canonicalize (strip + lowercase) so every lane persists + looks up the SAME
    # slug the catalog stores — a mixed-case source_system can never miss the catalog now.
    system = normalize_source_system(source_system) or None
    row = (_catalog_row(vault, system, tenant_id)
           if catalog_row is _CATALOG_UNREAD else catalog_row)
    requested_target = (target_url or "").strip() or None
    # Client-supplied pattern is validated strictly; catalog fallback leniently.
    resolved_pattern = (
        validate_success_pattern(success_pattern)
        if success_pattern is not None
        else _catalog_pattern(row, system)
    )
    catalog_target = ((row or {}).get("login_url") or "").strip() or None
    if requested_target:
        resolved_target = requested_target
        provenance = _LANE_TARGET_SOURCE[lane]
    elif catalog_target:
        # Server-resolved from the portal catalog — the case the FE relies on, since it
        # sends only ``source_system``.
        resolved_target = catalog_target
        provenance = TargetSource.CATALOG
    else:
        resolved_target = None
        provenance = TargetSource.NONE
    identity = SessionIdentity(
        source_system=system,
        target_url=resolved_target,
        success_pattern=resolved_pattern,
        target_source=provenance,
    )
    if not identity.is_probeable:
        # Deterministic, resolvable degradation — no navigable target was resolved, so
        # there is nothing to open. Logged so an operator can curate the portal catalog
        # (login_url) instead of discovering an ``UNPROBEABLE`` outcome later. A missing
        # success_pattern is NOT logged here (D-3): it is a fast-path, not a
        # pre-requisite — the probe still runs and the differential decides.
        logger.info(
            "session identity for portal %s is not probeable (no navigable target) → "
            "probe will report unknown until the portal catalog login_url is curated",
            system,
        )
    return identity


def resolve_inherited_identity(
    vault, meta: dict, *, tenant_id: str, lane: SessionLane = SessionLane.CAPTURE
) -> SessionIdentity:
    """Re-resolve the identity of a session that is being CAPTURED into an existing row.

    * a stored pattern that still compiles is kept (a user-chosen pattern is not
      clobbered by the catalog);
    * a missing/invalid stored pattern falls back to the portal catalog — this is the
      deterministic repair path for legacy rows written before the policy was validated;
    * a stored provenance inside the closed set is preserved when the target did not
      change, so a capture never rewrites a ``catalog`` target as ``explicit``;
    * for a LEGACY row with no recorded provenance, evidence beats a guess: a target that
      equals the portal's catalog login URL is recorded as ``catalog``; otherwise the
      lane's own classification is used.
    """
    stored_pattern = meta.get("success_pattern")
    keep_pattern = compile_success_pattern(stored_pattern) is not None
    stored_target = (meta.get("target_url") or "").strip() or None
    system = (meta.get("source_system") or "").strip() or None
    row = _catalog_row(vault, system, tenant_id)
    identity = resolve_session_identity(
        vault,
        lane=lane,
        tenant_id=tenant_id,
        source_system=system,
        target_url=stored_target,
        success_pattern=stored_pattern if keep_pattern else None,
        catalog_row=row,
    )
    target_unchanged = identity.target_url == stored_target
    stored_provenance = (meta.get("target_source") or "").strip()
    if stored_provenance and target_unchanged:
        try:
            return replace(identity, target_source=TargetSource(stored_provenance))
        except ValueError:
            logger.warning(
                "session row carries unknown target_source %r → re-derived", stored_provenance
            )
    catalog_login = ((row or {}).get("login_url") or "").strip() or None
    if identity.target_url and identity.target_url == catalog_login:
        return replace(identity, target_source=TargetSource.CATALOG)
    return identity


def persist_session_identity(
    vault,
    session_key: str,
    identity: SessionIdentity,
    *,
    tenant_id: str | None = None,
    base_meta: dict | None = None,
    status: str | None = None,
) -> dict:
    """Write ``identity`` (plus optional carried-over meta/status) onto the session row.

    Returns the meta dict that was written, so the caller can reuse the resolved values
    without re-reading. Empty/invalid values are never written: :meth:`as_meta` omits
    them, and the vault UPDATE COALESCEs EVERY metadata column (TD-0123) — so an omitted
    key keeps the existing value instead of blanking it. A partial write (a status
    transition, or a recording-capture ``base_meta`` that carries only a name) can never
    null a stored ``target_url`` / ``success_pattern`` / ``name`` / ``status``.
    """
    meta = dict(base_meta or {})
    meta.update(identity.as_meta())
    if status:
        meta["status"] = status
    vault._write_meta(session_key, meta, tenant_id=tenant_id)
    return meta


__all__ = [
    "InvalidSessionPolicy",
    "SessionIdentity",
    "SessionLane",
    "persist_session_identity",
    "resolve_inherited_identity",
    "resolve_session_identity",
]
