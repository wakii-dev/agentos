"""Session metadata + status lifecycle for
:class:`~services.runtime.session_vault.SessionVault`.

Everything that reads or writes the NON-SECRET columns of ``sessions`` — never the
ciphertext, with one deliberate exception: :meth:`revoke` blanks ``encrypted`` as part
of the canonical soft-delete.

  * rename / transfer_owner — owner-authorized at the route layer
  * revoke / mark_expired   — status lifecycle (revoke wipes the blob, mark_expired
    keeps it so a re-login can upsert over it)
  * list_sessions / find_session_by_entity — owner- and tenant-scoped listings
  * read_meta / _read_meta / _write_meta   — the metadata row accessors

Split out of ``session_vault.py`` (file-size guardrail); the code is unchanged and
still reached only through ``SessionVault``. Uses ``self._conn()`` from the owner.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger("agentos.runtime.session_vault_metadata")

# Closed set of anonymous-side values the differential cache may persist (R-10 / D-5).
# ``indeterminate`` is deliberately excluded — a cache miss beats a cached non-answer.
_OBSERVED_AUTH_GATE_SIDES = ("auth", "non_auth")


def revoke_session_row(conn, key: str, *, tenant_id: str | None = None) -> bool:
    """The canonical session soft-delete UPDATE, on a CALLER-OWNED connection.

    ONE statement, ONE owner: :meth:`SessionVaultMetadataMixin.revoke` runs it on its own
    connection, and the API revoke transaction (MR394 package 2B operation 4) runs the
    SAME statement on the transaction that also writes the remediation snapshot and
    removes the bindings — so a snapshot failure rolls the revoke back with it.

    Blanks ``encrypted`` as part of the soft-delete (the row survives for audit; the
    secret does not). Tenant-scoped when ``tenant_id`` is given. Returns ``True`` when a
    row was updated; the caller (not this helper) decides whether zero rows is an error.
    Does NOT commit — the connection owner does.
    """
    with conn.cursor() as cur:
        if tenant_id is not None:
            cur.execute(
                "UPDATE sessions SET revoked=TRUE, status='revoked', encrypted=%s "
                "WHERE key=%s AND tenant_id=%s",
                (b"", key, tenant_id),
            )
        else:
            cur.execute(
                "UPDATE sessions SET revoked=TRUE, status='revoked', encrypted=%s "
                "WHERE key=%s",
                (b"", key),
            )
        return (cur.rowcount or 0) > 0


def _rename_on_conn(con, key: str, name: str, *, name_source: str = "user",
                    tenant_id: str | None = None) -> bool:
    """The rename UPDATE (name + provenance) on a CALLER-OWNED connection — no commit.

    Extracted so both :meth:`SessionVaultMetadataMixin.rename` (own txn) and the
    re-login supersede (shared txn with the binding sweep + revoke) run the SAME
    statement — one place, no duplicated SQL. Assumes ``name`` is already validated
    non-blank by the caller. Returns True when a row was updated."""
    if tenant_id is not None:
        cur = con.execute(
            "UPDATE sessions SET name=%s, name_source=%s WHERE key=%s AND tenant_id=%s",
            (name, name_source, key, tenant_id))
    else:
        cur = con.execute(
            "UPDATE sessions SET name=%s, name_source=%s WHERE key=%s",
            (name, name_source, key))
    return (cur.rowcount or 0) > 0


@dataclass(frozen=True)
class _PolicyProbe:
    """The three fields ``policy_outcome`` reads, and nothing else.

    Deliberately not the full ``ProbeContext``: the list projection has no decrypted blob and
    must not decrypt one just to answer "is this session configured".
    """

    success_pattern: str | None
    target_url: str | None
    target_source: str | None


class SessionVaultMetadataMixin:
    """Metadata/lifecycle half of :class:`SessionVault` (mixin — never instantiated)."""

    def rename(self, key: str, name: str, *, tenant_id: str | None = None,
               name_source: str = "user") -> bool:
        """Rename a session (owner-authorized at the route layer). Returns True when
        found + updated, False when not found / wrong tenant. Raises ValueError for
        empty/blank name (caller should validate first, but belt-and-braces).

        ``name_source`` records the provenance stamped alongside the new name
        (session-name-continuity R-01): a direct user rename is ``'user'`` (default);
        the re-login carry-over calls with ``'inherited'``."""
        name = name.strip()
        if not name:
            raise ValueError("name must not be blank")
        con = self._conn()
        try:
            ok = _rename_on_conn(con, key, name, name_source=name_source, tenant_id=tenant_id)
            con.commit()
            return ok
        finally:
            con.close()

    def transfer_owner(self, key: str, new_owner: str, *, tenant_id: str | None = None) -> bool:
        """Reassign a session's owner (R-10, admin only at the route layer).

        Used when the original owner leaves; the worker bindings are unchanged so
        runtime replay keeps working, while the new owner becomes responsible for
        re-login. Returns False if the session doesn't exist (within tenant)."""
        con = self._conn()
        try:
            if tenant_id is not None:
                cur = con.execute(
                    "UPDATE sessions SET actor=%s WHERE key=%s AND tenant_id=%s",
                    (new_owner, key, tenant_id),
                )
            else:
                cur = con.execute("UPDATE sessions SET actor=%s WHERE key=%s", (new_owner, key))
            con.commit()
            return cur.rowcount > 0
        finally:
            con.close()

    def revoke(self, key: str, actor: str | None = None, tenant_id: str | None = None) -> None:
        if tenant_id is not None:
            meta = self._read_meta(key, tenant_id=tenant_id)
            if meta is None:
                return  # not found or tenant mismatch — silent no-op
        con = self._conn()
        try:
            # ONE soft-delete statement, shared with the transactional API revoke.
            revoke_session_row(con, key)
            con.commit()
        finally:
            con.close()

    def mark_expired(self, key: str, *, tenant_id: str | None = None,
                     expected_generation: int | None = None) -> bool:
        """Mark a session EXPIRED (portal-dead) WITHOUT wiping its blob — a real
        liveness probe found it bounced to the login page even though the DB TTL had
        not lapsed (the portal killed it early). Sets ``status='expired'`` +
        ``expires_at=NOW()`` so ``check_liveness`` reports it dead going forward. The
        encrypted blob is KEPT (unlike :meth:`revoke`) so a re-login upserts fresh
        over it. Tenant-scoped; missing / other-tenant / already-revoked → ``False``
        (no raise).

        ``expected_generation`` is the credential generation observed when the probe
        started. When provided, the DEAD write applies only while that generation still
        matches; a re-capture makes the stale verdict a harmless ``False`` no-op. ``None``
        preserves the backward-compatible unconditional lifecycle operation."""
        # Values stay parameterized; only fixed literal predicates are composed.
        clauses = ["key=%s", "revoked=FALSE"]
        params: list = [key]
        if tenant_id is not None:
            clauses.append("tenant_id=%s")
            params.append(tenant_id)
        if expected_generation is not None:
            clauses.append("credential_generation=%s")
            params.append(expected_generation)
        con = self._conn()
        try:
            cur = con.execute(
                "UPDATE sessions SET status='expired', expires_at=NOW() WHERE "
                + " AND ".join(clauses),
                tuple(params),
            )
            ok = (cur.rowcount or 0) > 0
            con.commit()
            return ok
        finally:
            con.close()

    def record_auth_gate(self, key: str, side: str, target: str | None,
                         *, tenant_id: str | None = None) -> None:
        """Persist the differential-observed anonymous auth-gate for a session (R-10 / D-5).

        ``target`` is the effective probe target the ``side`` was measured on; it is stored
        alongside so a later probe reuses the cache ONLY when the target is unchanged (a
        gate observed on URL A must not be trusted for a different URL B — R-10 hardening).

        Idempotent UPDATE that writes ONLY the ``observed_*`` columns — it never touches
        ``success_pattern`` / ``target_url`` / ``status``, so the probe's cache can never
        overwrite the policy a user or the portal catalog configured. Best-effort: an
        invalid side is ignored and a write failure is logged, never raised — the cache is
        a latency optimisation, and a failed write simply means the next probe re-runs the
        live differential (self-healing). Only ``auth`` / ``non_auth`` are accepted;
        ``indeterminate`` is never cached (a miss beats a cached non-answer)."""
        if side not in _OBSERVED_AUTH_GATE_SIDES:
            logger.warning(
                "record_auth_gate ignored non-cacheable side %r for session %s", side, key
            )
            return
        con = self._conn()
        try:
            if tenant_id is not None:
                con.execute(
                    "UPDATE sessions SET observed_auth_gate=%s, observed_auth_gate_at=NOW(), "
                    "observed_auth_gate_target=%s WHERE key=%s AND tenant_id=%s",
                    (side, target, key, tenant_id),
                )
            else:
                con.execute(
                    "UPDATE sessions SET observed_auth_gate=%s, observed_auth_gate_at=NOW(), "
                    "observed_auth_gate_target=%s WHERE key=%s",
                    (side, target, key),
                )
            con.commit()
        except Exception as exc:  # noqa: BLE001 - cache write is best-effort, self-healing
            logger.warning(
                "record_auth_gate failed for %s (exception_type=%s)",
                key,
                type(exc).__name__,
            )
        finally:
            con.close()

    def mark_probe_alive(self, key: str, *, tenant_id: str | None = None,
                         expected_generation: int | None = None) -> None:
        """Stamp ``last_probe_alive_at=NOW()`` when a probe finds the session ALIVE (R-11 / D-6).

        Best-effort UPDATE that touches ONLY ``last_probe_alive_at`` — it never touches
        status / success_pattern / observed_auth_gate or any other column. A non-NULL value
        tells the badge the session was probe-proven alive (treated same as having a pattern
        for badge purposes). Self-corrects: a dead-probe marks the session expired; a
        (re)capture clears the column.

        ``expected_generation`` (R-11 race guard) is the ``credential_generation`` the probe
        read when it STARTED. When provided, the stamp is applied ONLY if the row's
        generation still matches — so a probe of an OLD credential that completes AFTER a
        re-capture (which bumps the generation) becomes a no-op instead of pinning stale
        proof onto the new credential. ``None`` skips the guard (unconditional stamp).

        Guard: does nothing if key is blank. Never raises — logs a warning on failure."""
        if not key or not key.strip():
            return
        # Parameterized WHERE assembled from fixed literal clauses only (no interpolation).
        clauses = ["key=%s"]
        params: list = [key]
        if tenant_id is not None:
            clauses.append("tenant_id=%s")
            params.append(tenant_id)
        if expected_generation is not None:
            clauses.append("credential_generation=%s")
            params.append(expected_generation)
        con = self._conn()
        try:
            con.execute(
                "UPDATE sessions SET last_probe_alive_at=NOW() WHERE " + " AND ".join(clauses),
                tuple(params),
            )
            con.commit()
        except Exception as exc:  # noqa: BLE001 - best-effort, never raise
            logger.warning(
                "mark_probe_alive failed for %s (exception_type=%s)",
                key,
                type(exc).__name__,
            )
        finally:
            con.close()

    def list_sessions(self, *, tenant_id: str | None = None,
                       actor: str | None = None, is_admin: bool = False) -> list[dict]:
        """List sessions. Human callers see only their own (actor filter)
        unless is_admin; tenant scoping still applies as the outer bound."""
        # ``success_pattern`` / ``target_source`` are selected only to DERIVE the readiness
        # flag below (TD-0129); neither is projected, so the wire contract is unchanged and
        # no policy text is exposed to a client.
        cols = ("SELECT s.key, s.actor, s.source_system, s.entity, s.name, "
                # Catalog fallbacks are NULLIF(btrim()) too — same normalisation as
                # ``probe_context`` (DRY): a whitespace-only catalog login_url/pattern must
                # resolve to NULL, not masquerade as a configured value, so the derived
                # badge stays byte-for-byte consistent with the gate's own producer.
                "COALESCE(NULLIF(btrim(s.target_url), ''), NULLIF(btrim(pc.login_url), '')) "
                "  AS target_url, "
                "s.status, "
                "extract(epoch from s.created_at) as created_at, "
                "extract(epoch from s.expires_at) as expires_at, s.revoked, "
                "COALESCE(NULLIF(btrim(s.success_pattern), ''), "
                "         NULLIF(btrim(pc.success_pattern), '')) AS _resolved_pattern, "
                "s.target_source AS _target_source, "
                "extract(epoch from s.last_probe_alive_at) AS _last_probe_alive_at "
                "FROM sessions s "
                # TD-0140: the catalog is per-tenant, so the join must match on tenant
                # too — otherwise a listed session could show another tenant's resolved
                # target/pattern.
                "LEFT JOIN portal_catalog pc ON pc.source_system = s.source_system "
                "                           AND pc.tenant_id = s.tenant_id")
        clauses: list[str] = []
        params: list = []
        if tenant_id is not None:
            clauses.append("s.tenant_id=%s")
            params.append(tenant_id)
        # R-01: scope to owner unless admin
        if not is_admin and actor is not None:
            clauses.append("s.actor=%s")
            params.append(actor)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        con = self._conn()
        try:
            rows = con.execute(
                cols + where + " ORDER BY s.created_at DESC", tuple(params),
            ).fetchall()
        finally:
            con.close()
        from .session_outcome import policy_outcome
        from services.runtime._engine_stub import _EngineRemoved
        compile_success_pattern = _EngineRemoved('compile_success_pattern')

        results = []
        for r in rows:
            d = dict(r)
            if d.get("created_at") is not None:
                d["created_at"] = float(d["created_at"])
            if d.get("expires_at") is not None:
                d["expires_at"] = float(d["expires_at"])
            # TD-0129 (3-state, D-4) — the tile used to read "active" for a session the run
            # gate refuses. Readiness is DERIVED here (no browser) through the SAME producer
            # the gate uses. It is now THREE-valued because a 2-state boolean can no longer
            # tell the truth after D-1: a pattern-null navigable session is neither "ready"
            # (only a probe can prove it via the differential) nor "not configured" (it is
            # perfectly probeable). Deriving 3 states keeps badge↔gate parity:
            #   • not_configured — policy_outcome convicts (no navigable target → UNPROBEABLE)
            #                      → badge red, as before.
            #   • ready          — navigable target AND a compilable fast-path pattern
            #                      → badge green "active".
            #   • verifiable     — navigable target, NO usable pattern → only the browser
            #                      probe/differential can decide → neutral "needs
            #                      verification" (never green, never red).
            # Transient unknowns (pool outage) are deliberately NOT represented: they are an
            # operator event, counted by agentos_session_gate_infra_refusals_total (TD-0131).
            resolved_pattern = d.pop("_resolved_pattern", None)
            outcome = policy_outcome(
                _PolicyProbe(resolved_pattern, d.get("target_url"),
                             d.pop("_target_source", None)),
                session_key=d["key"],
            )
            # R-11 / D-6: ``last_probe_alive_at IS NOT NULL`` = a live probe proved this
            # session alive. Treated the same as having a compiled success_pattern for badge
            # purposes (DRY with session-has-pattern). Self-corrects via expires_at +
            # mark_expired (dead-probe), same as pattern-session. Cleared on (re)capture.
            last_probe_alive_at = d.pop("_last_probe_alive_at", None)
            if outcome is not None:
                policy_state = "not_configured"
            elif compile_success_pattern(resolved_pattern) is not None:
                policy_state = "ready"
            elif last_probe_alive_at is not None:
                policy_state = "ready"  # probe-alive evidence (R-11, same as having a pattern)
            else:
                policy_state = "verifiable"
            d["policy_state"] = policy_state
            # Back-compat: pre-3-state consumers read the boolean, which is TRUE only for
            # the green "ready" state (a "verifiable" session is not yet runnable-proven).
            d["policy_ready"] = policy_state == "ready"
            d["policy_reason"] = None if outcome is None else outcome.reason.value
            results.append(d)
        return results

    def find_session_by_entity(self, entity: str, *, source_system: str | None = None,
                               tenant_id: str | None = None) -> dict | None:
        """Resolve the most recent ACTIVE (not revoked, not expired) captured session
        bound to ``entity`` (e.g. HCM/HNI/DAG), optionally scoped to a portal +
        tenant. Used by the Wave 2 ``foreach`` iteration to bind a per-entity
        session/token when a worker runs once per entity. Returns the row or None.
        """
        clauses = ["entity=%s", "revoked = FALSE",
                   "(expires_at IS NULL OR expires_at > NOW())"]
        params: list = [entity]
        if source_system is not None:
            clauses.append("source_system=%s")
            params.append(source_system)
        if tenant_id is not None:
            clauses.append("tenant_id=%s")
            params.append(tenant_id)
        con = self._conn()
        try:
            row = con.execute(
                "SELECT key, actor, source_system, entity, tenant_id, "
                "extract(epoch from expires_at) as expires_at "
                "FROM sessions WHERE " + " AND ".join(clauses)
                + " ORDER BY created_at DESC LIMIT 1",
                tuple(params),
            ).fetchone()
        finally:
            con.close()
        if not row:
            return None
        d = dict(row)
        if d.get("expires_at") is not None:
            d["expires_at"] = float(d["expires_at"])
        return d

    def read_meta(self, key: str, *, tenant_id: str | None = None) -> dict | None:
        """Public read-only accessor for a session's metadata row (name, status,
        source_system, …). Thin wrapper over the internal ``_read_meta`` so callers
        (e.g. the dead-session enrichment in the former run route) never reach into a
        private method — keeps the vault free to change its storage internals."""
        return self._read_meta(key, tenant_id=tenant_id)

    def _read_meta(self, key: str, *, tenant_id: str | None = None) -> dict | None:
        con = self._conn()
        try:
            row = con.execute(
                "SELECT key, actor, source_system, entity, name, name_source, target_url, "
                "success_pattern, target_source, status, tenant_id, "
                "extract(epoch from created_at) as created_at, "
                "extract(epoch from expires_at) as expires_at, revoked "
                "FROM sessions WHERE key=%s", (key,),
            ).fetchone()
        finally:
            con.close()
        if not row:
            return None
        if tenant_id is not None and dict(row).get("tenant_id") != tenant_id:
            return None
        return dict(row)

    def _write_meta(self, key: str, meta: dict, *, tenant_id: str | None = None) -> None:
        con = self._conn()
        try:
            # TD-0123: EVERY metadata column is COALESCE'd — an omitted key must NEVER
            # clear a column. This matches the ``SessionIdentity`` contract ("None fields
            # are NOT written (COALESCE keeps any existing value) — absence is never
            # persisted as an empty string") and closes the residual where a reduced write
            # (e.g. a status transition, or a recording-capture ``base_meta`` that carries
            # only a name) silently NULLed ``name``/``target_url``/``success_pattern``/
            # ``status`` — blanking a probe policy a user or the portal catalog configured.
            #   * entity (2026-07-27 audit): load-bearing for ``find_session_by_entity`` and
            #     ``foreach bind_by="entity"`` — a blanked entity broke per-entity binding.
            #   * source_system: only a portal-resolving caller (recording capture) sets it.
            #   * target_source (MR394 package 2B): bound AFTER source_system on purpose —
            #     the parameter positions of the earlier columns are pinned by
            #     characterization tests, so COALESCE wrapping never reorders a bind.
            #   * name_source (session-name-continuity R-01): only a resolving caller sets it.
            # last_probe_alive_at is the ONE column unconditionally cleared (R-11 / D-6):
            # _write_meta is only called from persist_session_identity (capture/create
            # flow), so a fresh capture = new credential → old probe-alive evidence is invalid.
            if tenant_id is not None:
                con.execute(
                    "UPDATE sessions SET entity=COALESCE(%s, entity), "
                    "name=COALESCE(%s, name), target_url=COALESCE(%s, target_url), "
                    "success_pattern=COALESCE(%s, success_pattern), status=COALESCE(%s, status), "
                    "source_system=COALESCE(%s, source_system), "
                    "target_source=COALESCE(%s, target_source), "
                    "name_source=COALESCE(%s, name_source), "
                    "expires_at=COALESCE(to_timestamp(%s), expires_at), "
                    "last_probe_alive_at=NULL "
                    "WHERE key=%s AND tenant_id=%s",
                    (meta.get("entity"), meta.get("name"), meta.get("target_url"),
                     meta.get("success_pattern"), meta.get("status"),
                     meta.get("source_system"), meta.get("target_source"),
                     meta.get("name_source"),
                     meta.get("expires_at"), key, tenant_id),
                )
            else:
                con.execute(
                    "UPDATE sessions SET entity=COALESCE(%s, entity), "
                    "name=COALESCE(%s, name), target_url=COALESCE(%s, target_url), "
                    "success_pattern=COALESCE(%s, success_pattern), status=COALESCE(%s, status), "
                    "source_system=COALESCE(%s, source_system), "
                    "target_source=COALESCE(%s, target_source), "
                    "name_source=COALESCE(%s, name_source), "
                    "expires_at=COALESCE(to_timestamp(%s), expires_at), "
                    "last_probe_alive_at=NULL WHERE key=%s",
                    (meta.get("entity"), meta.get("name"), meta.get("target_url"),
                     meta.get("success_pattern"), meta.get("status"),
                     meta.get("source_system"), meta.get("target_source"),
                     meta.get("name_source"),
                     meta.get("expires_at"), key),
                )
            con.commit()
        finally:
            con.close()
