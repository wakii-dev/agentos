"""Session ↔ worker bindings for :class:`~services.runtime.session_vault.SessionVault`.

Owns every read/write of ``session_worker_binding`` plus the re-login inheritance sweep
across ``skill_recordings`` / ``workflow_session_bindings``:

  * :meth:`SessionVaultBindingsMixin.bind_worker` / :meth:`unbind_worker` /
    :meth:`bound_workers` — the worker authority the vault's service-caller read gate
    checks (R-02)
  * :meth:`mark_service_eligible` / :meth:`service_eligible_bindings` — tenant-level
    SERVICE SESSION delegation for unattended scheduled runs (board F-1)
  * :meth:`inherit_bindings` — move every binding of a dead session onto the fresh
    one a re-login minted

Split out of ``session_vault.py`` (file-size guardrail); the code is unchanged and
still reached only through ``SessionVault``. Uses ``self._conn()`` from the owner.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class SupersedeCode(StrEnum):
    """Internal transition outcomes mapped to canonical API problems at the route."""

    SUCCESS = "SUCCESS"
    SESSION_NOT_FOUND = "SESSION_NOT_FOUND"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    SOURCE_SYSTEM_MISMATCH = "SOURCE_SYSTEM_MISMATCH"
    SESSION_NOT_READY = "SESSION_NOT_READY"
    RESOURCE_CONFLICT = "RESOURCE_CONFLICT"


@dataclass(frozen=True)
class SupersedeOutcome:
    """Result of the locked OLD → NEW transition; never serialized directly."""

    code: SupersedeCode
    counts: dict[str, int] = field(default_factory=lambda: {
        "recordings": 0,
        "workflow_bindings": 0,
        "worker_bindings": 0,
    })
    name_inherited: bool = False
    inherited_name: str | None = None
    resource_id: str | None = None
    loser_retired: bool = False


def _inherit_bindings_on_conn(con, old_key: str, new_key: str, *,
                              tenant_id: str | None = None) -> dict:
    """Move EVERY binding of OLD onto NEW on a CALLER-OWNED connection — no commit.

    Extracted so both :meth:`SessionVaultBindingsMixin.inherit_bindings` (own txn) and
    :meth:`supersede` (shared txn with the name-carry + revoke) run the SAME three
    statements — one place, no duplicated SQL. Returns a per-surface rowcount."""
    counts = {"recordings": 0, "workflow_bindings": 0, "worker_bindings": 0}
    # 1) recording-first: re-point taught recordings to the fresh session.
    if tenant_id is not None:
        cur = con.execute(
            "UPDATE skill_recordings SET session_ref=%s "
            "WHERE session_ref=%s AND tenant_id=%s",
            (new_key, old_key, tenant_id),
        )
    else:
        cur = con.execute(
            "UPDATE skill_recordings SET session_ref=%s WHERE session_ref=%s",
            (new_key, old_key),
        )
    counts["recordings"] = cur.rowcount
    # 2) workflow-scoped snapshot bindings (bump bound_at so newest-wins).
    if tenant_id is not None:
        cur = con.execute(
            "UPDATE workflow_session_bindings SET session_key=%s, bound_at=NOW() "
            "WHERE session_key=%s AND tenant_id=%s",
            (new_key, old_key, tenant_id),
        )
    else:
        cur = con.execute(
            "UPDATE workflow_session_bindings SET session_key=%s, bound_at=NOW() "
            "WHERE session_key=%s",
            (new_key, old_key),
        )
    counts["workflow_bindings"] = cur.rowcount
    # 3) legacy global worker bindings — copy onto the new key (conflict-safe), drop old.
    con.execute(
        "INSERT INTO session_worker_binding "
        "(session_key, worker_id, bound_by, bound_at, service_eligible, authorized_by) "
        "SELECT %s, worker_id, bound_by, NOW(), service_eligible, authorized_by "
        "FROM session_worker_binding WHERE session_key=%s "
        "ON CONFLICT (session_key, worker_id) DO UPDATE SET bound_at=NOW()",
        (new_key, old_key),
    )
    cur = con.execute(
        "DELETE FROM session_worker_binding WHERE session_key=%s", (old_key,),
    )
    counts["worker_bindings"] = cur.rowcount
    return counts


class SessionVaultBindingsMixin:
    """Binding/delegation half of :class:`SessionVault` (mixin — never instantiated)."""

    # ── session ↔ worker binding (R-02) ──────────────────────────────────
    def bind_worker(self, key: str, worker_id: str, *, bound_by: str | None = None) -> None:
        con = self._conn()
        try:
            # Re-binding the SAME (session_key, worker_id) must REFRESH bound_at — every
            # session resolver picks "newest wins" (ORDER BY b.bound_at DESC: see
            # session_preflight.resolve + session_vault.bound_sessions). With the prior
            # DO NOTHING a re-selected session kept its stale bound_at and lost to a
            # later-bound one, so the worker kept running the OLD session even after the
            # user re-assigned this one. DO UPDATE bumps the timestamp → the user's most
            # recent assignment always wins. Generic: one binding write, every UC.
            con.execute(
                "INSERT INTO session_worker_binding (session_key, worker_id, bound_by) "
                "VALUES (%s, %s, %s) ON CONFLICT (session_key, worker_id) DO UPDATE SET "
                "bound_at = NOW(), bound_by = EXCLUDED.bound_by",
                (key, worker_id, bound_by),
            )
            con.commit()
        finally:
            con.close()

    def unbind_worker(self, key: str, worker_id: str) -> None:
        con = self._conn()
        try:
            con.execute(
                "DELETE FROM session_worker_binding WHERE session_key=%s AND worker_id=%s",
                (key, worker_id),
            )
            con.commit()
        finally:
            con.close()

    def bound_workers(self, key: str) -> list[str]:
        con = self._conn()
        try:
            rows = con.execute(
                "SELECT worker_id FROM session_worker_binding WHERE session_key=%s", (key,),
            ).fetchall()
        finally:
            con.close()
        return [r["worker_id"] for r in rows]

    # ── tenant-level SERVICE SESSION (MR-O / board F-1) ──────────────────
    def mark_service_eligible(self, key: str, worker_id: str, *, by: str,
                              eligible: bool = True) -> bool:
        """Flip a binding's ``service_eligible`` flag for UNATTENDED reuse by a
        SCHEDULED/Autopilot run (board F-1). The session's human OWNER (or admin)
        delegates ONE binding to a fetch-worker; ``service_session_bindings``
        resolves only eligible, tenant-matched, non-revoked bindings at fire time.

        Sets ``authorized_by`` to ``by`` when authorizing (kept as the forensic
        record of who delegated, even after a later revoke). The caller (route
        layer) is responsible for ownership/role gating BEFORE this is called — this
        method assumes that check passed. Binds a real BOOLEAN. Returns True when a
        binding row matched (the binding must already exist via ``bind_worker``)."""
        con = self._conn()
        try:
            cur = con.execute(
                "UPDATE session_worker_binding SET service_eligible=%s, authorized_by=%s "
                "WHERE session_key=%s AND worker_id=%s",
                (bool(eligible), by, key, worker_id),
            )
            con.commit()
            return cur.rowcount > 0
        finally:
            con.close()

    def service_eligible_bindings(self, *, tenant_id: str,
                                  worker_ids: set[str] | None = None) -> list[dict]:
        """``[{session_key, worker_id}]`` for SERVICE-ELIGIBLE, NON-revoked bindings
        whose session lives in ``tenant_id`` (board F-1). Optionally narrowed to a
        set of ``worker_ids`` (the fetch workers a given run actually needs). Fail-
        closed + tenant-scoped: only ``service_eligible`` bindings of NON-revoked
        sessions IN this tenant. Used by ``session_preflight.service_session_bindings``
        to build the scheduled run's ``_session_worker_map``."""
        clauses = ["b.service_eligible = TRUE", "s.tenant_id = %s",
                   "COALESCE(s.revoked, FALSE) = FALSE"]
        params: list = [tenant_id]
        if worker_ids is not None:
            if not worker_ids:
                return []
            placeholders = ",".join(["%s"] * len(worker_ids))
            clauses.append(f"b.worker_id IN ({placeholders})")
            params.extend(sorted(worker_ids))
        con = self._conn()
        try:
            rows = con.execute(
                "SELECT b.session_key, b.worker_id FROM session_worker_binding b "
                "JOIN sessions s ON s.key = b.session_key "
                "WHERE " + " AND ".join(clauses)
                + " ORDER BY b.bound_at DESC",
                tuple(params),
            ).fetchall()
        finally:
            con.close()
        return [{"session_key": r["session_key"], "worker_id": r["worker_id"]} for r in rows]

    def inherit_bindings(self, old_key: str, new_key: str, *,
                         tenant_id: str | None = None) -> dict:
        """Move EVERY binding the OLD session held onto the NEW session (re-login).

        Re-login mints a NEW session id (``session_start`` → ``sess_<uuid>``) rather
        than refreshing the old row in place, so ALL THREE surfaces the runtime
        resolves a portal login through keep pointing at the now-dead old session:

          1. ``skill_recordings.session_ref``  — recording-first resolution (priority 1)
          2. ``workflow_session_bindings``      — workflow-scoped snapshot   (priority 2)
          3. ``session_worker_binding``          — legacy global binding      (priority 3)

        Without this the freshly captured session is orphaned and the run keeps
        failing "no bound login session" even though the user just logged back in.
        This is the generic Session-component fix (not per-workflow): any recording /
        workflow / worker that pointed at ``old_key`` follows the user's re-login.

        All updates run in ONE transaction; idempotent (re-running is a no-op once the
        old key has no rows left). Tenant-scoped on the tables that carry a tenant
        column (recordings, workflow_session_bindings); the global binding table is
        keyed by ``session_key`` alone. Returns a per-surface rowcount for audit."""
        con = self._conn()
        try:
            counts = _inherit_bindings_on_conn(con, old_key, new_key, tenant_id=tenant_id)
            con.commit()
        finally:
            con.close()
        return counts

    def supersede(self, old_key: str, new_key: str, *, tenant_id: str,
                  actor: str, is_admin: bool = False) -> SupersedeOutcome:
        """Authoritative OLD → NEW re-login transition on one locked transaction.

        Both rows are selected ``FOR UPDATE`` in key order before any decision. Tenant
        scope and owner-or-admin authorization are therefore checked against the same
        row versions that are mutated. NEW must be a non-revoked ``captured`` session
        from the same portal. Name carry is derived from locked OLD metadata; callers
        cannot supply stale provenance.

        A successful NEW records ``supersedes_session_key=OLD`` in this transaction.
        That internal lineage makes an exact retry safe: an already-winning NEW is never
        mistaken for a fresh losing candidate and revoked. If OLD was superseded by a
        different, unclaimed NEW, that fresh loser is soft-revoked and cleanup commits
        before ``RESOURCE_CONFLICT``. Every other refusal rolls back without mutation.
        """
        from .session_vault_metadata import _rename_on_conn, revoke_session_row

        if old_key == new_key:
            return SupersedeOutcome(
                code=SupersedeCode.RESOURCE_CONFLICT,
                resource_id=new_key,
            )

        con = self._conn()
        try:
            rows = con.execute(
                "SELECT key, actor, source_system, name, name_source, status, revoked, "
                "supersedes_session_key "
                "FROM sessions WHERE tenant_id=%s AND key IN (%s, %s) "
                "ORDER BY key FOR UPDATE",
                (tenant_id, old_key, new_key),
            ).fetchall()
            locked = {str(row["key"]): dict(row) for row in rows}

            def reject(code: SupersedeCode, resource_id: str) -> SupersedeOutcome:
                con.rollback()
                return SupersedeOutcome(code=code, resource_id=resource_id)

            for key in (new_key, old_key):
                if key not in locked:
                    return reject(SupersedeCode.SESSION_NOT_FOUND, key)

            caller = (actor or "").strip()
            if not caller:
                return reject(SupersedeCode.PERMISSION_DENIED, new_key)
            for key in (new_key, old_key):
                if not is_admin and locked[key].get("actor") != caller:
                    return reject(SupersedeCode.PERMISSION_DENIED, key)

            old_meta, new_meta = locked[old_key], locked[new_key]
            if bool(new_meta.get("revoked")) or new_meta.get("status") != "captured":
                return reject(SupersedeCode.SESSION_NOT_READY, new_key)

            old_portal = str(old_meta.get("source_system") or "").strip()
            new_portal = str(new_meta.get("source_system") or "").strip()
            if old_portal != new_portal:
                return reject(SupersedeCode.SOURCE_SYSTEM_MISMATCH, new_key)

            # A NEW row with lineage has already won a committed supersede. This covers
            # an exact retry (same OLD) and prevents a valid successor from being reused
            # for, or retired as the loser of, another OLD transition.
            prior_origin = str(new_meta.get("supersedes_session_key") or "").strip()
            if prior_origin:
                return reject(SupersedeCode.RESOURCE_CONFLICT, old_key)

            if bool(old_meta.get("revoked")) or old_meta.get("status") == "revoked":
                if not revoke_session_row(con, new_key, tenant_id=tenant_id):
                    raise RuntimeError("locked losing successor disappeared")
                con.commit()
                return SupersedeOutcome(
                    code=SupersedeCode.RESOURCE_CONFLICT,
                    resource_id=old_key,
                    loser_retired=True,
                )

            old_name = str(old_meta.get("name") or "").strip()
            old_name_source = str(old_meta.get("name_source") or "auto")
            carry_name = old_name if old_name and old_name_source != "auto" else None

            lineage = con.execute(
                "UPDATE sessions SET supersedes_session_key=%s "
                "WHERE key=%s AND tenant_id=%s AND supersedes_session_key IS NULL",
                (old_key, new_key, tenant_id),
            )
            if (lineage.rowcount or 0) != 1:
                raise RuntimeError("locked successor lineage changed during supersede")

            counts = _inherit_bindings_on_conn(
                con, old_key, new_key, tenant_id=tenant_id
            )
            name_inherited = False
            if carry_name:
                name_inherited = _rename_on_conn(
                    con,
                    new_key,
                    carry_name,
                    name_source="inherited",
                    tenant_id=tenant_id,
                )
                if not name_inherited:
                    raise RuntimeError("locked successor disappeared during name carry")
            if not revoke_session_row(con, old_key, tenant_id=tenant_id):
                raise RuntimeError("locked source session disappeared during supersede")
            con.commit()
            return SupersedeOutcome(
                code=SupersedeCode.SUCCESS,
                counts=counts,
                name_inherited=name_inherited,
                inherited_name=carry_name if name_inherited else None,
            )
        finally:
            con.close()
