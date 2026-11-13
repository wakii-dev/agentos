"""Session store for AI Team Creation (G5).

PostgreSQL ONLY (MR394 Stage 18 / Package 3B): one ``team_sessions`` row per
draft, the whole draft held in the ``data`` JSONB column. There is no in-memory
runtime backend and no selector — a non-PostgreSQL DSN fails loud at construction
(see ``_teams_session_backend``). DSN from AGENTOS_DB_URL through
``services.api.config.get_db_url``.

Ownership map:

  * this module — the persistence owner: connect, plain read (:meth:`TeamsSessionStore.get`),
    merge-write (:meth:`TeamsSessionStore.update`), list, conditional deactivate/delete,
    and the TRANSACTION-SCOPED door :meth:`TeamsSessionStore.locked_session`.
    ``update`` remains THE single generic write door; the four named trial
    transitions are the only writers of the trial authority keys.
  * ``_teams_session_locked`` — :class:`LockedSession`: one locked row + its live
    cursor, so a read and its write share one transaction (TD-0086).
  * ``teams_trial_state`` — the pure lifecycle rules, states and fail-loud errors.
  * ``_teams_trial_transitions`` — the four named transitions
    (begin / invalidate / not-ready / complete-with-CAS).
  * ``_teams_session_verdict`` — the TD-0030 two-halves invariant applied by the
    generic write door.
  * ``_teams_session_backend`` — DSN validation; PostgreSQL or a loud refusal.

Concurrency shape:

  * :meth:`get` is a plain, lock-free ``SELECT`` (~20 read call sites; it must not
    take row locks). A transition instead opens :meth:`locked_session`, which is
    ``SELECT … FOR UPDATE`` scoped by tenant AND session.
  * :meth:`update` is a top-level shallow ``data = data || patch`` merge. It now
    (a) refuses to carry the trial authority keys, (b) refuses the contradictory
    empty-verdict-with-rows pair, and (c) routes any verdict-CLEARING patch through
    the locked no-verdict transition, so every wizard reset bumps the generation and
    drops the active run without a per-route branch.
  * completion is a compare-and-set; ``rowcount`` 0 there means STALE, not missing.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import uuid4

from . import _teams_trial_transitions as _transitions
from ._teams_session_backend import is_postgres_url as _is_postgres_url  # noqa: F401
from ._teams_session_backend import require_postgres_dsn
from ._teams_session_locked import DraftVersionStale, LockedSession  # noqa: F401 — re-export
from ._teams_session_verdict import (
    apply_trial_verdict_invariant as _apply_trial_verdict_invariant,  # noqa: F401
)
from .teams_trial_state import (
    TrialStartToken,
    assert_no_lifecycle_keys,
    assert_verdict_halves_agree,
    is_invalidating_patch,
)

# teams-unified-flow (R-01 / OQ-4): the binary entry-mode fork (``wizard`` vs
# ``conversational``) is GONE — /workflows/new is now ONE unified flow. There is no
# per-session start surface to persist or rehydrate; chat is a persistent assistant
# at every step (R-11), not a mode. The funnel is tagged by the step-1 input type
# (text/upload/both) at the telemetry layer, not by a session field.


#: The owner's rows as a SQL RELATION, for a read that must UNION ``team_sessions`` with
#: another table in ONE keyset query (``runtime.cowork_my_work``, "Việc của tôi"). Same
#: tenant + owner scope as :meth:`TeamsSessionStore.list_by_owner`; named params
#: ``%(tenant)s`` / ``%(owner)s``. The statement text stays here (closed SQL set, #1607).
OWNER_SESSIONS_RELATION = (
    "SELECT s.id, s.created_at, s.updated_at, s.data->>'status' AS status, "
    "s.data->>'name' AS name FROM team_sessions s "
    "WHERE s.tenant_id = %(tenant)s AND s.data->>'owner' = %(owner)s")

class TeamsSessionStore:
    """PostgreSQL-backed session store keyed by session_id."""

    def __init__(self, db_url: str | None = None) -> None:
        if not db_url:
            from services.api.config import get_db_url
            db_url = get_db_url()
        # Fail loud at CONSTRUCTION (Package 3B): before 3B a non-PostgreSQL DSN
        # silently produced a process-local in-memory store, so drafts vanished on
        # restart with no error. There is no degraded mode any more.
        self._dsn = require_postgres_dsn(db_url)

    def _conn(self):
        from psycopg.rows import dict_row

        from services.runtime.db_pool import direct_connect
        return direct_connect(self._dsn, row_factory=dict_row)

    def create_session(self, tenant_id: str, *, owner: str | None = None, name: str | None = None) -> str:
        from psycopg.types.json import Json
        session_id = f"ts_{uuid4().hex[:12]}"
        data = {
            "session_id": session_id,
            "tenant_id": tenant_id,
            "owner": owner,
            "name": name,
            "status": "draft",
            "phase": "recruit",
            "analysis": None,
            "team_proposal": None,
            "current_graph": None,
            "skill_specs": None,
            "uploaded_file_path": None,
            "uploaded_file_name": None,
            "uploaded_file_key": None,
            "uploaded_file_backend": None,
            # R-2 (Issue 2): the requirement text the user typed at step 1 (file
            # optional). Persisted for audit trace; default empty string.
            "typed_description": "",
        }
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO team_sessions (id, tenant_id, data) VALUES (%s, %s, %s)",
                    (session_id, tenant_id, Json(data)),
                )
            conn.commit()
        return session_id

    def get(self, session_id: str) -> dict[str, Any] | None:
        """The whole draft blob for ``session_id``, or ``None``.

        The PLAIN read door. Keyed on ``id`` only — NOT tenant-scoped (the route
        layer applies the tenant/owner gate, see ``_teams_session.require_session``) —
        and takes NO row lock, deliberately: ~20 read call sites (draft detail,
        propose, activate, chat …) must not serialise on each other. A read that
        OPENS A TRANSITION uses :meth:`locked_session` instead, which is
        ``SELECT … FOR UPDATE`` scoped by tenant AND session.
        """
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT data FROM team_sessions WHERE id = %s", (session_id,))
                row = cur.fetchone()
        if row is None:
            return None
        return row["data"]

    def get_scoped(self, session_id: str, tenant_id: str) -> dict[str, Any] | None:
        """The whole draft blob for ``session_id`` IFF it belongs to ``tenant_id``, else
        ``None`` (TD-0085).

        The TENANT-SCOPED plain read door — a cross-tenant id is INDISTINGUISHABLE from a
        missing one. Unlike :meth:`get` (keyed on id alone, tenant gate applied at the
        route via ``require_session``), this carries the tenant predicate so a NON-route
        caller — e.g. the recording auto-capture resolving a draft NAME for a session
        label — reads through the owner instead of issuing its own raw ``team_sessions``
        SQL. Lock-free like :meth:`get`. Fail-loud on infra errors (never swallowed here);
        a not-found / cross-tenant row is the clean ``None`` return, not an exception."""
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM team_sessions WHERE id = %s AND tenant_id = %s",
                    (session_id, tenant_id),
                )
                row = cur.fetchone()
        if row is None:
            return None
        return row["data"]

    def list_by_owner(self, tenant_id: str, owner: str, *,
                      limit: int | None = None, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        """Drafts owned by ``owner`` within ``tenant_id``, newest-created first →
        ``(rows, total)``. updated_at is merged into each blob for display but does
        not affect order. ``total`` is the FULL post-filter count (same WHERE as
        the page query); ``rows`` is the ``limit``/``offset`` slice (the whole list
        when ``limit`` is None). The tenant + owner predicate scopes BOTH the COUNT
        and the page query — mirror of the in-memory backend (backend-agnostic)."""
        with self._conn() as conn:
            with conn.cursor() as cur:
                # COUNT with the SAME WHERE as the page query (exact post-filter total).
                cur.execute(
                    "SELECT COUNT(*) AS n FROM team_sessions "
                    "WHERE tenant_id = %s AND data->>'owner' = %s",
                    (tenant_id, owner),
                )
                total = int(cur.fetchone()["n"])
                page_sql = (
                    "SELECT data, updated_at FROM team_sessions "
                    "WHERE tenant_id = %s AND data->>'owner' = %s "
                    "ORDER BY created_at DESC"
                )
                params: list[Any] = [tenant_id, owner]
                if limit is not None:
                    page_sql += " LIMIT %s OFFSET %s"
                    params.extend([limit, offset])
                cur.execute(page_sql, tuple(params))
                rows = cur.fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            blob = dict(r["data"])
            updated = r["updated_at"]
            blob["updated_at"] = updated.isoformat() if updated is not None else None
            out.append(blob)
        return out, total

    def list_all(self, *, limit: int | None = None, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        """ALL drafts across EVERY tenant + owner (platform.admin only), newest-created
        first → ``(rows, total)``. Mirror of :func:`list_by_owner` with no scope."""
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS n FROM team_sessions")
                total = int(cur.fetchone()["n"])
                page_sql = "SELECT data, updated_at FROM team_sessions ORDER BY created_at DESC"
                params: list[Any] = []
                if limit is not None:
                    page_sql += " LIMIT %s OFFSET %s"
                    params.extend([limit, offset])
                cur.execute(page_sql, tuple(params))
                rows = cur.fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            blob = dict(r["data"])
            updated = r["updated_at"]
            blob["updated_at"] = updated.isoformat() if updated is not None else None
            out.append(blob)
        return out, total

    def delete(self, session_id: str) -> bool:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM team_sessions WHERE id = %s", (session_id,))
                deleted = cur.rowcount > 0
            conn.commit()
        return deleted

    def deactivate_if_exists(self, session_id: str, tenant_id: str) -> bool:
        """Tenant-scoped: move an existing session to ``deactivated`` + clear its
        activation. Reuses the atomic ``data || %s::jsonb`` write with an added
        ``tenant_id`` filter (defense in depth). Missing session or wrong tenant →
        ``False`` (rowcount==0, no raise) — the session may already be gone."""
        from psycopg.types.json import Json
        payload = {"status": "deactivated", "activation": None}
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE team_sessions SET data = data || %s::jsonb, updated_at = NOW() "
                    "WHERE id = %s AND tenant_id = %s",
                    (Json(payload), session_id, tenant_id),
                )
                ok = cur.rowcount > 0
            conn.commit()
        return ok

    def delete_if_deactivated(self, session_id: str, tenant_id: str) -> bool:
        """Tenant-scoped hard-delete guarded by ``data->>'status' == 'deactivated'``
        — never nukes a session that was re-activated. Missing/other-tenant/other-
        status → ``False``."""
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM team_sessions WHERE id = %s AND tenant_id = %s "
                    "AND data->>'status' = 'deactivated'",
                    (session_id, tenant_id),
                )
                ok = cur.rowcount > 0
            conn.commit()
        return ok

    # ── transaction-scoped access (TD-0086) ────────────────────────────────

    @contextmanager
    def locked_session(
        self, session_id: str, tenant_id: str | None = None
    ) -> Iterator[LockedSession]:
        """One connection, one transaction, the row locked ``FOR UPDATE``.

        THE door every trial transition uses. ``_conn()`` opens a fresh connection
        per call, so before this existed a lock could not span a read and its write
        and no compare-and-set was expressible. Yields a :class:`LockedSession`
        carrying the freshly-read blob and the live cursor; leaving the block commits,
        raising rolls back (psycopg 3 connection-context semantics), so a fail-loud
        transition can never leave a partial write.

        ``tenant_id`` scopes the lock AND every write issued through the handle. It is
        optional only so the generic ``update`` door keeps its current signature for
        the ~35 non-trial call sites; the trial transitions always pass it.

        Missing row (or wrong tenant) → ``KeyError``, matching ``update``.
        """
        # ONE statement construction (no duplicated literal): the tenant clause is
        # appended, so there is exactly one ``FOR UPDATE`` in the codebase governing
        # every transition. Plain ``FOR UPDATE``, never ``SKIP LOCKED`` — a competing
        # start must WAIT and then observe the winner's committed generation.
        sql = "SELECT data FROM team_sessions WHERE id = %s"
        params: list[Any] = [session_id]
        if tenant_id is not None:
            sql += " AND tenant_id = %s"
            params.append(tenant_id)
        sql += " FOR UPDATE"
        locked: LockedSession | None = None
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, tuple(params))
                row = cur.fetchone()
                if row is None:
                    raise KeyError(f"Session {session_id} not found")
                locked = LockedSession(
                    session_id=session_id,
                    tenant_id=tenant_id,
                    data=row["data"],
                    cursor=cur,
                )
                yield locked
        # Committed (the ``with`` exited cleanly): wake the doors for each merge (D-13).
        from services.runtime import teach_events

        for event in locked.events if locked is not None else ():
            teach_events.publish(event)

    # ── named trial transitions (the ONLY writers of the authority keys) ────

    def begin_trial(self, session_id: str, tenant_id: str) -> TrialStartToken:
        """Open a trial revision → ``(generation, run_id)``. Latest start wins."""
        return _transitions.begin_trial(self, session_id, tenant_id)

    def invalidate_trial(
        self, session_id: str, tenant_id: str | None = None, /, **patch: Any
    ) -> int:
        """``no_verdict``: bump the generation, drop the active run and both halves.

        The two scope arguments are POSITIONAL-ONLY (senior review [P2]): the blob itself
        carries ``tenant_id`` / ``session_id`` keys, so a caller re-asserting one of them
        in the same patch as a verdict clear would otherwise collide with this signature
        and raise ``TypeError`` instead of writing.
        """
        return _transitions.invalidate_trial(self, session_id, tenant_id, patch)

    def record_trial_not_ready(
        self, session_id: str, tenant_id: str, *, latest: dict[str, Any]
    ) -> int:
        """``not_ready``: rows AND every stale per-mode green cleared atomically."""
        return _transitions.record_not_ready(self, session_id, tenant_id, latest=latest)

    def complete_trial(
        self,
        session_id: str,
        tenant_id: str,
        *,
        generation: int,
        run_id: str,
        summary: dict[str, Any],
        mode_key: str,
        results: list[dict[str, Any]],
    ) -> None:
        """``executed`` under compare-and-set. Rowcount 0 → ``StaleTrialError``."""
        _transitions.complete_trial(
            self, session_id, tenant_id,
            generation=generation, run_id=run_id,
            summary=summary, mode_key=mode_key, results=results,
        )

    def update(self, session_id: str, /, *, expect_tenant: str | None = None,
               expect_version: int | None = None, **kwargs: Any) -> int:
        """Merge ``kwargs`` into the draft blob. Missing row → ``KeyError``.

        ``session_id`` is POSITIONAL-ONLY so a blob key of the same name cannot collide
        with the parameter (senior review [P2]); every one of the ≈40 call sites already
        passes it positionally.

        THE generic write door. ``data || %s::jsonb`` is a TOP-LEVEL shallow merge:
        a nested value is replaced wholesale, and unknown keys already on the row
        survive (what makes an old reader forward-compatible with a newer writer).

        Package 3B added three rules, all at this one point so no route can bypass
        them:

          1. the trial authority keys are REFUSED here — only a named transition may
             move them (:func:`teams_trial_state.assert_no_lifecycle_keys`);
          2. an empty verdict written together with non-empty rows is REFUSED as
             contradictory instead of being silently honoured;
          3. a verdict-CLEARING patch (``trial_status={}`` / ``trial_results=[]`` —
             the shape every wizard reset already uses) is routed through the locked
             ``no_verdict`` transition, so it bumps the generation and drops the
             active run in the same transaction. A trial that started before the
             reset can therefore no longer complete.

        ``expect_tenant`` adds the tenant predicate the door historically lacked
        (TD-0083) for callers that know it; the trial lane always supplies it.

        Spec teach-recorded-workflow-e2e D-13 (T-6): every write bumps the row's
        ``draft_version`` and appends a ``draft_patch`` event (``changed`` = the patch
        keys) in the SAME transaction, published after commit — so Portal and Cowork
        see every change in order. ``expect_version`` makes the write a
        compare-and-set on that version (``PATCH /teach/{id}``): a mismatch raises
        :class:`DraftVersionStale` and writes nothing. Returns the new version.
        """
        from psycopg.types.json import Json

        from services.runtime import teach_events

        assert_no_lifecycle_keys(kwargs)
        assert_verdict_halves_agree(kwargs)
        if is_invalidating_patch(kwargs):
            if expect_version is not None:
                raise ValueError("expect_version is not supported on a verdict-clearing patch")
            _apply_trial_verdict_invariant(kwargs)
            self.invalidate_trial(session_id, expect_tenant, **kwargs)
            return self.draft_version(session_id)
        _apply_trial_verdict_invariant(kwargs)
        sql = ("UPDATE team_sessions SET data = data || %s::jsonb, "
               "draft_version = draft_version + 1, updated_at = NOW() WHERE id = %s")
        params: list[Any] = [Json(kwargs), session_id]
        if expect_tenant is not None:
            sql += " AND tenant_id = %s"
            params.append(expect_tenant)
        if expect_version is not None:
            sql += " AND draft_version = %s"
            params.append(int(expect_version))
        sql += " RETURNING draft_version"
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, tuple(params))
                row = cur.fetchone()
                if row is None:
                    if expect_version is not None and self._exists(cur, session_id, expect_tenant):
                        raise DraftVersionStale(session_id)
                    raise KeyError(f"Session {session_id} not found")
                version = int(row["draft_version"])
            event = teach_events.append_in_tx(
                conn, session_id=session_id, kind="draft_patch",
                payload={"draft_version": version, "changed": sorted(kwargs)},
                door=teach_events.current_door())
            conn.commit()
        teach_events.publish(event)
        return version

    @staticmethod
    def _exists(cur: Any, session_id: str, tenant_id: str | None) -> bool:
        sql = "SELECT 1 FROM team_sessions WHERE id = %s"
        params: list[Any] = [session_id]
        if tenant_id is not None:
            sql += " AND tenant_id = %s"
            params.append(tenant_id)
        cur.execute(sql, tuple(params))
        return cur.fetchone() is not None

    def draft_version(self, session_id: str) -> int:
        """Current ``draft_version`` of a session (``KeyError`` when missing)."""
        counters = self.sync_state(session_id)
        if counters is None:
            raise KeyError(f"Session {session_id} not found")
        return counters[0]

    def sync_state(self, session_id: str) -> tuple[int, int] | None:
        """``(draft_version, last_event_seq)`` — what two doors sync on (D-13)."""
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT draft_version, last_event_seq FROM team_sessions "
                            "WHERE id = %s", (session_id,))
                row = cur.fetchone()
        if row is None:
            return None
        return int(row["draft_version"]), int(row["last_event_seq"])

    def list_sessions(self, tenant_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT data FROM team_sessions WHERE tenant_id = %s", (tenant_id,))
                rows = cur.fetchall()
        return [r["data"] for r in rows]

    def _reset(self) -> None:
        """Test helper — clear all sessions."""
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM team_sessions")
            conn.commit()


# Module singleton
_store: TeamsSessionStore | None = None


def get_teams_session_store() -> TeamsSessionStore:
    """The process-wide PostgreSQL store.

    Package 3B removed the runtime backend SELECTOR: there is exactly one backend
    and a non-PostgreSQL DSN raises out of ``TeamsSessionStore.__init__`` instead of
    degrading to process-local state.
    """
    global _store
    if _store is None:
        from services.api.config import get_db_url

        _store = TeamsSessionStore(get_db_url())
    return _store


def reset_store() -> None:
    """Test helper."""
    global _store
    _store = None
