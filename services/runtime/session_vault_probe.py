"""Liveness-probe material for :class:`~services.runtime.session_vault.SessionVault`.

The SYSTEM read used by the session-liveness producer. It decrypts the stored blob to
open the portal and classify a login bounce, so it deliberately skips the human
owner/role gate — and therefore hands ONLY the Playwright storage state plus the
server-resolved probe policy back to its in-process caller, never to a user and never to
a log.

Two accessors, ONE connection each and ONE decrypt path:

* :meth:`probe_context` (MR394 Stage 13) — everything the typed producer needs: the
  metadata a verdict can be derived from without a browser (``revoked``, ``status``,
  ``expires_at``) plus the persisted probe policy (``target_url``,
  ``success_pattern``, ``target_source``). Two statements on the one connection: the
  session row, then the optional recording boundary whose post-login page widens the
  success marker (see :mod:`session_recording_policy` — a hand-typed catalog regex was a
  silent single point of failure). It returns a row for EVERY existing session,
  including ones that are unprobeable, because "why is this unprobeable" is exactly what
  the typed outcome has to report instead of silently skipping the key.
* :meth:`probe_material` — the legacy ``(storage_state, target_url)`` tuple, kept for
  callers that predate the typed producer. It now delegates to :meth:`probe_context`
  (one implementation, no duplicated SQL/decrypt).

Split out of ``session_vault.py`` (file-size guardrail); reached only through
``SessionVault``.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from .log_redaction import redacted_cause

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ProbeContext:
    """Everything the liveness producer needs about ONE session row."""

    session_key: str
    actor: str | None
    revoked: bool
    status: str | None
    expires_at: float | None
    target_url: str | None
    success_pattern: str | None
    target_source: str | None
    storage_state: dict | None = field(repr=False)
    """Decrypted Playwright storage state — cookies and origin tokens.

    ``repr=False`` is defence in depth, not decoration: no current path renders this
    object, but an auto-generated ``__repr__`` would put live session cookies into any
    future log line, exception message or traceback frame that happens to include the
    context. Keep it out of ``repr`` so that leak can never be one careless log call away.
    """
    blob_decoded: bool
    """``False`` when the row has no blob or the blob could not be decoded — the caller
    types that as unprobeable instead of treating it as "no cookies, probably alive"."""
    observed_auth_gate: str | None = None
    """Cached differential auth-gate for THIS session (R-10 / D-5): the observed anonymous
    side ∈ ``auth`` / ``non_auth``, or ``None`` when never observed. Session-OWN column —
    no catalog fallback — and kept SEPARATE from ``success_pattern`` so the probe's cache
    can never overwrite user/catalog policy. Defaults to ``None`` so pre-D-5 constructors
    (and legacy rows) are a cache miss → a live differential runs and refreshes it."""
    observed_auth_gate_at: float | None = None
    """Wall-clock epoch (seconds) when ``observed_auth_gate`` was written, for TTL
    self-healing. ``None`` when never observed."""
    observed_auth_gate_target: str | None = None
    """The effective target URL ``observed_auth_gate`` was measured on (R-10 hardening).
    The cached side is a valid differential input ONLY for the SAME target — a later probe
    reuses it only when the current effective target matches this, else it is a miss (the
    target changed, e.g. a catalog ``login_url`` edit → re-measure). ``None`` on legacy
    rows / never observed."""
    credential_generation: int | None = None
    """Monotonic counter bumped on every credential write (``put``). The probe reads it at
    START; both ``mark_probe_alive`` and context-derived ``mark_expired`` writes apply only
    while it is UNCHANGED, so a probe of an OLD credential that finishes after a re-capture
    cannot stamp or expire the replacement. ``None`` is reserved for constructors/tests
    that omit it."""


class SessionVaultProbeMixin:
    """Probe half of :class:`SessionVault` (mixin — never instantiated)."""

    def probe_context(self, key: str, *, tenant_id: str | None = None) -> ProbeContext | None:
        """Return the probe context for ``key``, or ``None`` when the session row does
        not exist in this tenant scope (the caller types that as unprobeable).

        Never raises for a corrupt blob: ``blob_decoded=False`` carries that fact.
        """
        con = self._conn()
        try:
            # The probe policy is PERSISTED per session at creation time, but legacy rows
            # predate that column and a 2026-07-27 audit measured every existing session
            # carrying a blank pattern. A pattern is now an optional fast-path, so those
            # rows must inherit only the catalog facts that actually exist rather than be
            # rejected before differential validation. Falling back to the
            # portal catalog for the same ``source_system`` resolves from the identical
            # source of truth the capture lane already uses (``resolve_inherited_identity``),
            # so a legacy session can inherit a curated fast-path without a one-time SQL
            # backfill. A pattern is optional: when neither row nor catalog has one, the
            # navigable target still flows to the differential oracle; only a missing
            # target degrades to ``UNPROBEABLE``. Fail-closed is preserved because no
            # pattern-null path can return ALIVE without a real auth delta.
            #
            # ``target_source`` is the provenance of the TARGET URL (``session_identity``:
            # catalog | explicit | captured | none), so it may only report ``catalog`` when
            # the TARGET itself was resolved from the catalog — never merely because the
            # pattern was. A row that carries its own target keeps an unrecorded provenance
            # (typed as the closed ``none`` sentinel), which is what the stored column and
            # ``migrations/sessions_policy_backfill`` also converge to. Blank catalog values
            # are normalised to NULL so whitespace can never masquerade as a resolved one.
            # ``(tenant_id, source_system)`` is the table's PRIMARY KEY, so this LEFT JOIN
            # can never fan a session row out; a NULL/unknown ``source_system`` simply
            # matches nothing and leaves the policy absent (still fail-closed). The join
            # MUST carry ``pc.tenant_id = s.tenant_id`` (TD-0140): without it a session
            # would inherit whichever tenant's copy the planner happened to reach, i.e.
            # another tenant could define this session's probe target and ALIVE oracle.
            row = con.execute(
                "SELECT s.key, s.actor, s.encrypted, "
                "COALESCE(NULLIF(btrim(s.target_url), ''), NULLIF(btrim(pc.login_url), '')) "
                "  AS target_url, "
                "COALESCE(NULLIF(btrim(s.success_pattern), ''), "
                "         NULLIF(btrim(pc.success_pattern), '')) AS success_pattern, "
                "COALESCE(NULLIF(btrim(s.target_source), ''), "
                "         CASE WHEN NULLIF(btrim(s.target_url), '') IS NULL "
                "                   AND NULLIF(btrim(pc.login_url), '') IS NOT NULL "
                "              THEN 'catalog' END) AS target_source, "
                "s.status, s.tenant_id, s.revoked, "
                "extract(epoch from s.expires_at) AS expires_at, "
                # R-10 / D-5: the cached differential auth-gate is a SESSION-OWN fact
                # (no catalog fallback) — the probe learned it about THIS session.
                "s.observed_auth_gate, "
                "extract(epoch from s.observed_auth_gate_at) AS observed_auth_gate_at, "
                "s.observed_auth_gate_target, "
                "s.credential_generation "
                "FROM sessions s "
                "LEFT JOIN portal_catalog pc ON pc.source_system = s.source_system "
                "                           AND pc.tenant_id = s.tenant_id "
                "WHERE s.key=%s",
                (key,),
            ).fetchone()
            recording = (
                self._recording_boundary(con, key, dict(row).get("tenant_id"))
                if row else None
            )
        finally:
            con.close()
        if not row:
            return None
        d = dict(row)
        if tenant_id is not None and d.get("tenant_id") != tenant_id:
            return None
        storage_state, decoded = self._decode_probe_blob(d.get("encrypted"))
        expires_at = d.get("expires_at")
        observed_at = d.get("observed_auth_gate_at")
        return ProbeContext(
            session_key=key,
            actor=d.get("actor"),
            revoked=bool(d.get("revoked")),
            status=d.get("status"),
            expires_at=float(expires_at) if expires_at is not None else None,
            target_url=d.get("target_url"),
            success_pattern=self._with_recording_hint(
                key, d.get("success_pattern"), recording
            ),
            target_source=d.get("target_source"),
            observed_auth_gate=d.get("observed_auth_gate"),
            observed_auth_gate_at=float(observed_at) if observed_at is not None else None,
            observed_auth_gate_target=d.get("observed_auth_gate_target"),
            credential_generation=d.get("credential_generation"),
            storage_state=storage_state,
            blob_decoded=decoded,
        )

    @staticmethod
    def _recording_boundary(
        con: Any, key: str, tenant_id: str | None
    ) -> tuple[object, object] | None:
        """``(recorded_steps, session_phase_end)`` of the newest recording taught with
        THIS session, or ``None``.

        ``tenant_id`` is the SESSION row's tenant (NOT NULL in schema), and the recording
        must live in the same tenant — every other ``agent_recordings`` read in the
        codebase is tenant-scoped, and this one widens what counts as a live
        authenticated session, so a cross-tenant ``session_ref`` collision (or a
        maliciously planted row) must never be allowed to define "logged in" for a
        session it does not own. A ``None``/mismatched tenant simply yields no hint.

        Read inside the caller's open connection so a probe still costs one connection.
        A failure here degrades to "no hint" and is logged, never raised: the recording is
        an OPTIONAL enrichment of the probe policy, and a missing table or a permission
        error must not turn a probeable session into an infrastructure refusal.
        """
        try:
            row = con.execute(
                "SELECT recorded_steps, session_phase_end FROM agent_recordings "
                "WHERE session_ref=%s AND tenant_id=%s "
                "AND session_phase_end IS NOT NULL "
                "ORDER BY recorded_at DESC LIMIT 1",
                (key, tenant_id),
            ).fetchone()
        except Exception as exc:  # noqa: BLE001 - optional enrichment, degrade-to-resolvable
            # TD-0149: a DB read — log only the exception TYPE so a psycopg error message
            # (which can name the connection host/DSN) never reaches the log.
            logger.warning(
                "recording lookup failed for session %s (exception_type=%s)",
                key, redacted_cause(exc),
            )
            return None
        if not row:
            return None
        d = dict(row)
        return d.get("recorded_steps"), d.get("session_phase_end")

    @staticmethod
    def _with_recording_hint(
        key: str, pattern: str | None, recording: tuple[object, object] | None
    ) -> str | None:
        """OR the recording-derived success marker into ``pattern`` (TD: probe evidence).

        The catalog pattern keeps precedence and is never replaced — see
        ``session_recording_policy`` for why the derived marker is a narrow escaped
        literal and for every case it refuses to derive at all.
        """
        if recording is None:
            return pattern
        from .session_recording_policy import success_hint_from_recording, widen_success_pattern

        hint = success_hint_from_recording(recording[0], recording[1], session_key=key)
        widened = widen_success_pattern(pattern, hint)
        if hint and widened != pattern:
            logger.info(
                "session %s: success pattern widened with the recording's post-login page "
                "(%s) — the probe can now recognise this session as logged in without the "
                "portal catalog naming that page",
                key, hint,
            )
        return widened

    def _decode_probe_blob(self, enc: Any) -> tuple[dict | None, bool]:
        """Decrypt + decode the session blob. Returns ``(storage_state, decoded)``."""
        from .session_state import extract_storage_state
        from .session_vault import decode_session_blob

        if isinstance(enc, memoryview):
            enc = bytes(enc)
        if not enc:
            return None, False
        try:
            payload = decode_session_blob(self._dec(enc))
        except Exception:  # noqa: BLE001 - a corrupt blob is unprobeable, not "dead"
            return None, False
        if not payload:
            return None, False
        return extract_storage_state(payload), True

    def probe_material(self, key: str, *, tenant_id: str | None = None):
        """Legacy accessor: ``(storage_state, target_url)`` or ``None`` when unprobeable
        (missing, wrong tenant, revoked, no blob, or no target_url).

        Kept for pre-typed callers; delegates to :meth:`probe_context` so there is one
        SQL/decrypt implementation.
        """
        ctx = self.probe_context(key, tenant_id=tenant_id)
        if ctx is None or ctx.revoked or not ctx.target_url or not ctx.blob_decoded:
            return None
        return (ctx.storage_state, ctx.target_url)
