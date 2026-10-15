"""Live record/replay session registry — DB-backed operations.

Backs multi-user concurrent record/replay (spec
``browser-record-multiuser-isolation``, Design A, R-1/R-2/R-6/R-8). Replaces the
process-local ``_active_recordings`` dict as the SOURCE OF TRUTH for live sessions
so concurrency is counted per-tenant, the live WS can be routed to the pool process
holding a session, and a GC can reap idle/orphaned sessions.

All reads are TENANT-SCOPED (``get`` returns ``None`` for a cross-tenant id — no
leak). Routes through the pooled ``Store._conn()`` (commit-on-clean-exit), never a
raw ``psycopg.connect`` — see the PG connection-exhaustion incident lesson. Rows are
``dict_row`` dicts. Ephemeral: deleted on stop/discard/GC (the durable recording
lives in ``skill_recordings``).
"""
from __future__ import annotations

from typing import Any, Optional

VALID_KINDS = ("record", "test_run")

_COLS = (
    "recording_id, session_id, skill_id, tenant_id, owner, kind, "
    "pool_endpoint, context_ref, owner_pod, status, started_at, last_seen_at"
)


def register(
    store: Any,
    *,
    recording_id: str,
    session_id: str,
    skill_id: str,
    tenant_id: str,
    owner: str,
    kind: str = "record",
    pool_endpoint: Optional[str] = None,
    context_ref: Optional[str] = None,
    owner_pod: Optional[str] = None,
) -> None:
    """Insert (or re-activate) a live session row. Idempotent on recording_id."""
    if kind not in VALID_KINDS:
        raise ValueError(f"invalid kind: {kind!r}")
    with store._conn() as con:
        store._exec(con, """
            INSERT INTO recording_sessions_live
                (recording_id, session_id, skill_id, tenant_id, owner, kind,
                 pool_endpoint, context_ref, owner_pod, status, last_seen_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', now())
            ON CONFLICT (recording_id) DO UPDATE SET
                pool_endpoint = EXCLUDED.pool_endpoint,
                context_ref   = EXCLUDED.context_ref,
                owner_pod     = EXCLUDED.owner_pod,
                status        = 'active',
                last_seen_at  = now()
        """, (recording_id, session_id, skill_id, tenant_id, owner, kind,
              pool_endpoint, context_ref, owner_pod))


def try_admit(
    store: Any,
    *,
    recording_id: str,
    session_id: str,
    skill_id: str,
    tenant_id: str,
    owner: str,
    kind: str,
    cap: int,
    owner_pod: Optional[str] = None,
) -> bool:
    """ATOMICALLY admit a session iff the tenant is under ``cap`` for ``kind``.

    Returns True (row inserted, status='active') when admitted, False when at/over
    cap (caller → 429). A per-tenant+kind transaction-scoped advisory lock serializes
    concurrent admits so two requests can't both pass the count check and overshoot
    the cap (the TOCTOU the separate count_active+register had). The lock auto-releases
    on commit. If admission fails downstream (browser won't start), the caller calls
    ``close()`` to roll the row back.

    ``owner_pod`` (owner-pod WS routing) is the admitting api pod's own address
    (``config.self_pod_addr()``) — stamped here at admission (the earliest point the
    owner is known), so a /stream WS landing on another replica can find the owner
    even if it arrives before ``set_routing``."""
    if kind not in VALID_KINDS:
        raise ValueError(f"invalid kind: {kind!r}")
    with store._conn() as con:
        store._exec(con, "SELECT pg_advisory_xact_lock(hashtextextended(?, 0))",
                    (f"recadmit:{tenant_id}:{kind}",))
        row = store._fetchone(con, """
            SELECT count(*) AS n FROM recording_sessions_live
             WHERE tenant_id = ? AND kind = ? AND status = 'active'
        """, (tenant_id, kind))
        if int(row["n"]) >= cap:
            return False
        store._exec(con, """
            INSERT INTO recording_sessions_live
                (recording_id, session_id, skill_id, tenant_id, owner, kind, owner_pod, status, last_seen_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'active', now())
            ON CONFLICT (recording_id) DO UPDATE SET
                owner_pod = EXCLUDED.owner_pod, status = 'active', last_seen_at = now()
        """, (recording_id, session_id, skill_id, tenant_id, owner, kind, owner_pod))
        return True


def set_routing(
    store: Any,
    recording_id: str,
    *,
    pool_endpoint: str,
    context_ref: Optional[str],
    owner_pod: Optional[str] = None,
) -> None:
    """Record which pool process/context holds the session (sticky WS routing).

    ``owner_pod`` (owner-pod WS routing): when provided, (re)stamp the owning api
    pod address; when ``None`` the existing value is PRESERVED (try_admit already
    stamped it at admission) — ``COALESCE`` so a routing note never clears it."""
    with store._conn() as con:
        store._exec(con, """
            UPDATE recording_sessions_live
               SET pool_endpoint = ?, context_ref = ?,
                   owner_pod = COALESCE(?, owner_pod), last_seen_at = now()
             WHERE recording_id = ?
        """, (pool_endpoint, context_ref, owner_pod, recording_id))


def touch(store: Any, recording_id: str) -> None:
    """Heartbeat — bump last_seen_at so the idle GC doesn't reap an active session."""
    with store._conn() as con:
        store._exec(con,
            "UPDATE recording_sessions_live SET last_seen_at = now() WHERE recording_id = ?",
            (recording_id,))


def get(store: Any, recording_id: str, *, tenant_id: str) -> Optional[dict]:
    """Tenant-scoped read. Returns ``None`` if absent, closed, OR cross-tenant."""
    with store._conn() as con:
        row = store._fetchone(con, f"""
            SELECT {_COLS} FROM recording_sessions_live
             WHERE recording_id = ? AND tenant_id = ? AND status <> 'closed'
        """, (recording_id, tenant_id))
    return dict(row) if row else None


def get_with_freshness(
    store: Any, recording_id: str, *, tenant_id: str, idle_seconds: int
) -> Optional[dict]:
    """Tenant-scoped read that also reports whether the row's heartbeat is STALE.

    Same scoping as ``get`` (``None`` if absent / closed / cross-tenant), but the
    returned dict carries an extra ``stale`` bool: True iff ``last_seen_at`` is older
    than ``idle_seconds`` — the SAME idle window the GC reaps with. The staleness
    comparison is done in SQL against Postgres' own ``now()`` (NOT the api process
    clock) so it is immune to clock skew between an api pod and PG.

    Used by the live-WS local-miss path (P2-C over-delete guard): at ``api`` replicas>1
    a local ``_active_recordings`` miss does NOT prove the session is dead — it may be
    live on ANOTHER replica, whose heartbeat keeps ``last_seen_at`` fresh. Only a STALE
    row is safe to treat as lost-on-restart and reap; a fresh row means "try the replica
    that owns it", never delete."""
    with store._conn() as con:
        row = store._fetchone(con, f"""
            SELECT {_COLS},
                   (last_seen_at < now() - make_interval(secs => ?)) AS stale
              FROM recording_sessions_live
             WHERE recording_id = ? AND tenant_id = ? AND status <> 'closed'
        """, (idle_seconds, recording_id, tenant_id))
    if not row:
        return None
    out = dict(row)
    out["stale"] = bool(out.get("stale"))
    return out


def close(store: Any, recording_id: str) -> None:
    """Remove the live row once its browser context is torn down."""
    with store._conn() as con:
        store._exec(con, "DELETE FROM recording_sessions_live WHERE recording_id = ?", (recording_id,))


def count_active(store: Any, *, tenant_id: str, kind: str) -> int:
    """Active session count for a tenant + kind — backs the per-tenant cap (R-1/R-2)."""
    with store._conn() as con:
        row = store._fetchone(con, """
            SELECT count(*) AS n FROM recording_sessions_live
             WHERE tenant_id = ? AND kind = ? AND status = 'active'
        """, (tenant_id, kind))
    return int(row["n"]) if row else 0


def gc_idle(store: Any, *, idle_seconds: int) -> list[dict]:
    """Atomically mark idle 'active' sessions 'closing' and return them for teardown.

    The caller tears down each session's browser context (best-effort) then calls
    ``close()``. Marking 'closing' in the same statement that selects them prevents
    two GC passes from double-reaping the same session (R-8)."""
    with store._conn() as con:
        rows = store._fetchall(con, """
            UPDATE recording_sessions_live
               SET status = 'closing'
             WHERE status = 'active'
               AND last_seen_at < now() - make_interval(secs => ?)
            RETURNING recording_id, session_id, skill_id, tenant_id, owner, kind,
                      pool_endpoint, context_ref
        """, (idle_seconds,))
    return [dict(r) for r in rows]


def sweep_orphan_closing(store: Any, *, stale_seconds: int) -> list[dict]:
    """Reap rows stuck in 'closing' past ``stale_seconds`` (spec
    browser-pool-preprod-enable §D-2 / R-2 orphan sweep).

    ``gc_idle`` flips a row to 'closing' and hands it to the reaper to tear down +
    ``close()``. If the reaper (or the api pod) DIES between the flip and the
    ``close()``, the row is stuck 'closing' forever — ``gc_idle`` only ever looks at
    'active' rows, so it will never be picked up again, yet it still occupies a
    PRIMARY KEY (a re-record of the same id would be served stale routing). This
    sweep finds those long-'closing' rows and DELETEs them so the registry
    self-heals after a crashed reaper. Returns the rows it removed (for logging)."""
    with store._conn() as con:
        rows = store._fetchall(con, """
            DELETE FROM recording_sessions_live
             WHERE status = 'closing'
               AND last_seen_at < now() - make_interval(secs => ?)
            RETURNING recording_id, session_id, skill_id, tenant_id, owner, kind,
                      pool_endpoint, context_ref
        """, (stale_seconds,))
    return [dict(r) for r in rows]
