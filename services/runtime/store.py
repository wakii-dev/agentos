"""Persistence for runs / approvals / audit events.

PostgreSQL only via psycopg (sync). AGENTOS_DB_URL must be set.
A non-postgresql:// URL RAISES — tests run on real PostgreSQL (see
``services/tests/conftest.py``).
"""
from __future__ import annotations

import json
import logging
import math
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Iterator
from zoneinfo import ZoneInfo

import psycopg  # noqa: F401 — re-exported / used in module docstring contract
from psycopg.types.json import Json
from .workflow_versions import pin_for_run as _pin   # R-21: the ONE pin/version path
from .tenant_stamp import inherited_tenant_params as _tparams, inherited_tenant_sql as _tsql
from .tools.approval_preview import strip_server_only as _server_only
from .run_waits import after_run_finished, close_open_approvals  # #1616 / #2111
from .triggers.ticket_scan_block import block_on_rejection, emit_scan_block  # #2352
from .migrations._status_vocab import RUN_PARKED_STATUSES as _RUN_PARKED_STATUSES  # #2111

logger = logging.getLogger("agentos.runtime.store")


_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def _to_pg_json_safe(obj: Any) -> Any:
    """Recursively coerce a value into a Postgres-``json``-valid shape: non-finite
    floats (``NaN`` / ``±Infinity``) become ``null``.

    The stdlib ``json`` emits these as the bare tokens ``NaN``/``Infinity`` which the
    Postgres ``json`` type REJECTS (``invalid input syntax for type json``). SQLite
    stored them as text, so this only ever surfaced on Postgres — the recurring
    "SQLite masks a prod bug" gap. pandas ``df.to_dict("records")`` yields
    ``float("nan")`` for a blank cell, so ANY run whose outputs carry a NaN (e.g. the
    quality/inventory usecases that keep some cells null) would otherwise make
    ``set_run_status`` fail forever and the run hang in ``running``.
    """
    if isinstance(obj, float):  # Python float + numpy.float64 (a float subclass)
        return obj if math.isfinite(obj) else None
    # numpy scalars (float32/16, int*, bool_) are NOT native Python types: a
    # non-finite numpy float would be str()-ified to "nan"/"inf" and a numpy int to
    # a quoted string by ``default=str`` — both silent value corruptions. Convert to
    # the native Python scalar via ``.item()`` and re-check (float NaN → null, int
    # stays an int, bool stays a bool). No hard numpy import.
    if type(obj).__module__ == "numpy" and hasattr(obj, "item"):
        try:
            return _to_pg_json_safe(obj.item())
        except (ValueError, AttributeError, TypeError):
            return obj
    if isinstance(obj, dict):
        return {k: _to_pg_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_pg_json_safe(v) for v in obj]
    return obj


def _pg_json_dumps(obj: Any) -> str:
    """``dumps`` for the psycopg ``Json`` adapter: strip non-finite floats, then dump
    with ``default=str`` so a stray non-JSON leaf (Decimal, datetime, numpy scalar)
    serializes instead of raising at the DB boundary."""
    return json.dumps(_to_pg_json_safe(obj), default=str)


def _now_dt() -> datetime:
    return datetime.now(_TZ)


def _distinct_approvers(signatures: list[dict]) -> set[str]:
    """Set of distinct approvers who have an *approve* signature so far."""
    return {
        s.get("approver") for s in signatures
        if isinstance(s, dict) and s.get("decision") == "approved" and s.get("approver")
    }


_TERMINAL_STATUSES = ("approved", "rejected", "cancelled")  # cancelled: its run ended (#2111)

# Run lifecycle terminal states — once a run reaches one of these its DB row must
# NOT be clobbered to a DIFFERENT terminal state (MR-F / Hazard-2: a cancelled run
# must stay cancelled even if a later except writes failed). ``degraded`` (F-2: skipped the
# asked-for step) and ``partially_failed`` (map collect) are terminal — else the reaper rewrites.
_RUN_TERMINAL_STATUSES = ("succeeded", "partially_failed", "failed", "cancelled", "degraded")
#: ``runs.error`` prefix the stale-run reaper writes (read by migrations/approvals_run_ended).
REAPED_ERROR_PREFIX = "Run timed out — orphaned"


def compute_decision(signatures: list[dict], required: int, status: str,
                     decided_by: str, comment: str | None, now: str,
                     current_status: str = "pending") -> dict:
    """Pure quorum state machine — the ONE place terminal truth is computed.

    Given the CURRENT signatures + required count and a NEW decision, return:
      ``{signatures, status, terminal, approvals, required, changed, no_op}``
    where ``signatures`` is the (possibly appended) new list, ``status`` the new
    approval status, ``terminal`` whether the run may now resume, ``approvals``
    the distinct-approve count, ``changed`` whether a signature was appended, and
    ``no_op`` whether this was a duplicate-approver no-op.

    ``current_status`` is the approval row's status BEFORE this decision. If it is
    already settled (``_TERMINAL_STATUSES``) the decision is a hard NO-OP:
    nothing is appended, ``terminal`` is False and ``changed``/``no_op`` reflect
    "already settled". This is what makes re-deciding an already-terminal approval
    safe — the row never re-flips terminal and the caller never signals/resumes the
    run a second time, even when two concurrent distinct-approver requests both pass
    an out-of-transaction pre-check before serializing on the row lock. (Defaults to
    ``pending`` so legacy callers are unaffected.)

    No I/O — both PgStore and TestStore feed it their loaded row + persist the
    result, so the two engines/stores agree byte-for-byte."""
    sigs = list(signatures or [])
    required = max(1, int(required or 1))
    already = _distinct_approvers(sigs)

    if current_status in _TERMINAL_STATUSES:
        # Already settled — re-decide is a hard no-op (no append, no re-signal).
        return {"signatures": sigs, "status": current_status, "terminal": False,
                "approvals": len(already), "required": required,
                "changed": False, "no_op": True}

    if status == "rejected":
        sigs.append({"approver": decided_by, "decision": "rejected",
                     "at": now, "comment": comment})
        return {"signatures": sigs, "status": "rejected", "terminal": True,
                "approvals": len(already), "required": required,
                "changed": True, "no_op": False}

    # status == "approved"
    if decided_by in already:
        # Idempotent: this approver already signed — no double-count, not terminal.
        return {"signatures": sigs, "status": "pending", "terminal": False,
                "approvals": len(already), "required": required,
                "changed": False, "no_op": True}

    sigs.append({"approver": decided_by, "decision": "approved",
                 "at": now, "comment": comment})
    count = len(already) + 1
    if count >= required:
        return {"signatures": sigs, "status": "approved", "terminal": True,
                "approvals": count, "required": required,
                "changed": True, "no_op": False}
    return {"signatures": sigs, "status": "pending", "terminal": False,
            "approvals": count, "required": required,
            "changed": True, "no_op": False}


def Store(db_url: str | Any | None = None) -> "PgStore":
    """Factory: returns a PgStore. PostgreSQL is the ONLY supported backend.

    A non-postgresql:// URL RAISES — the old SQLite ``TestStore`` fallback (and the
    production->test import it required) was removed in Stage 3. Tests run on real
    PostgreSQL via the kind cluster (``services/tests/conftest.py``).
    """
    if db_url is not None:
        target = str(db_url)
    else:
        from services.api.config import get_db_url
        target = get_db_url()
    if not target.startswith(("postgresql://", "postgres://")):
        scheme = target.split(":", 1)[0] if ":" in target else target
        raise RuntimeError(
            f"Store requires a postgresql:// URL (PostgreSQL-only; SQLite removed). "
            f"Got '{scheme}://...'. Set AGENTOS_DB_URL to a postgresql:// DSN."
        )
    return PgStore(target)


class PgStore:
    """Run/approval/audit persistence. PostgreSQL only."""

    dialect = "postgres"

    @property
    def _ph(self) -> str:
        return "%s"

    def __init__(self, db_url: str | None = None):
        if not db_url:
            from services.api.config import get_db_url
            db_url = get_db_url()
        self.dsn = db_url
        if not self.dsn or not self.dsn.startswith(("postgresql://", "postgres://")):
            raise RuntimeError(
                "AGENTOS_DB_URL must be a postgresql:// URL. "
                "Format: postgresql://<user>:<password>@<host>:5432/<database>"
            )
        # ONE schema apply per process per DSN — see ``migrations._apply_guard``.
        from .migrations import ensure_schema
        ensure_schema(self.dsn, self._conn)

    @contextmanager
    def _conn(self) -> Iterator[Any]:
        """Yield a run/approval/audit DB connection.

        Phase-2b: delegates to ``db_pool.pooled_connection`` — a pooled connection
        when the pool is available, else an automatic fallback to a direct
        ``psycopg.connect()`` (identical to the legacy behavior). Commit-on-clean-exit
        / rollback-on-error / always-return semantics are preserved EXACTLY.

        The process-wide ``RLock`` that previously serialized ALL runs/workflows DB
        I/O is GONE: the pool hands each caller its own connection, so per-connection
        isolation replaces global serialization (removing the throughput bottleneck).
        On the fallback path each ``psycopg.connect()`` is likewise an independent
        connection — also safe without the lock."""
        from .db_pool import pooled_connection

        with pooled_connection(self.dsn) as con:
            yield con

    @contextmanager
    def invocation_singleflight(self, invocation_id: str) -> Iterator[None]:
        """Serialize concurrent invocations sharing one ``invocation_id`` (MR-M /
        P0-5-residual single-flight).

        Temporal's at-least-once delivery + parallel branches can dispatch the SAME
        logical invocation (same ``run_id:task_id:attempt``) on two workers at once.
        Without mutual exclusion BOTH pass the pre-invoke cache check (no row yet)
        and BOTH run the adapter — double side-effects (double fetch / double
        write) and a racing INSERT/UPDATE on the invocation row.

        This opens ONE dedicated connection and takes a transaction-scoped Postgres
        advisory lock keyed on the invocation id (``pg_advisory_xact_lock`` over
        ``hashtextextended(invocation_id, 0)`` — a stable 64-bit key). The lock is
        held for the whole ``with`` body and auto-released when the transaction
        commits on clean exit (xact-scoped → no manual unlock, no leak on crash).
        The race loser blocks here until the winner commits, then re-checks the
        cache and returns the winner's persisted output instead of re-executing.

        Fail-safe: any error acquiring the lock (pool exhausted, DB hiccup) is
        logged and the body proceeds UNLOCKED — degrading to today's
        double-checked-locking-absent behaviour rather than failing the run."""
        from .db_pool import pooled_connection

        # Step 1 — acquire the lock on its OWN connection, fail-safe. A failure to
        # OPEN the connection or RUN the lock query degrades to unlocked; it must
        # NOT block the run. We only enter the locked body once the lock is held.
        try:
            cm = pooled_connection(self.dsn)
            con = cm.__enter__()
            try:
                con.cursor().execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (invocation_id,),
                )
            except Exception:
                # Lock query failed → release the connection and fall through to the
                # unlocked path (re-raise into the outer except for logging).
                cm.__exit__(*sys.exc_info())
                raise
        except Exception as exc:  # noqa: BLE001 - lock acquisition is best-effort
            logger.warning(
                "invocation_singleflight lock skipped (invocation=%s): %s — "
                "proceeding unlocked (degrade to no single-flight)",
                invocation_id, exc)
            yield
            return

        # Step 2 — lock is HELD. Run the body, then release the lock by closing the
        # connection context: commit-on-clean-exit (lock auto-released by the xact
        # commit) / rollback-on-body-error. A body exception PROPAGATES (the run must
        # fail loudly) — pooled_connection re-raises it after rollback.
        try:
            yield
        except BaseException:
            cm.__exit__(*sys.exc_info())
            raise
        else:
            cm.__exit__(None, None, None)

    def _exec(self, con, sql: str, params: tuple = ()) -> Any:
        cur = con.cursor()
        cur.execute(sql.replace("?", "%s"), params)
        return cur

    def _fetchone(self, con, sql: str, params: tuple = ()) -> Any:
        cur = self._exec(con, sql, params)
        return cur.fetchone()

    def _fetchall(self, con, sql: str, params: tuple = ()) -> list[Any]:
        cur = self._exec(con, sql, params)
        return cur.fetchall()

    def _now(self) -> datetime:
        return _now_dt()

    def _json(self, val: Any) -> Json:
        # ``dumps=_pg_json_dumps`` coerces NaN/Infinity → null so Postgres' ``json``
        # type accepts the value (else ``invalid input syntax for type json`` →
        # set_run_status retries forever → the run hangs). See _to_pg_json_safe.
        return Json(val if val is not None else {}, dumps=_pg_json_dumps)

    # ── Runs ────────────────────────────────────────────────────────────
    def create_run(self, workflow_id: str, workflow_version: str, inputs: dict[str, Any],
                   workspace: str, initiator: str | None = None,
                   workflow_version_id: str | None = None) -> str:
        # R-21/T-26: the ONLY non-test writer of ``runs`` → EVERY run is pinned HERE, at
        # one generic path (§0 inv.3). Rules + fallbacks: ``workflow_versions/store.py``.
        run_id = f"run_{uuid.uuid4().hex[:16]}"
        tenant_id = inputs.get("chain") or ""   # server-authoritative chain; '' = legacy
        with self._conn() as c:
            ver_id, ver = _pin(c.cursor(), workflow_id, workflow_version, workflow_version_id)
            self._exec(
                c,
                "INSERT INTO runs (run_id, workflow_id, workflow_version, workflow_version_id,"
                " status, started_at, inputs_json, workspace, initiator, tenant_id, worker_id)"
                " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"  # the owning worker AT START (one
                " (SELECT worker_id FROM workflows WHERE id = %s))",  # answer, every door)
                (run_id, workflow_id, ver, ver_id, "running", self._now(),
                 self._json(inputs), workspace, initiator, tenant_id, workflow_id),
            )
        self.audit(run_id=run_id, actor=initiator, event_type="run.created", payload={
            "workflow_id": workflow_id, "version": ver, "workflow_version_id": ver_id})
        return run_id

    def set_run_status(self, run_id: str, status: str, outputs: dict | None = None,
                       error: str | None = None) -> None:
        """Update run status; a TERMINAL row is never clobbered to a DIFFERENT terminal
        status (MR-F / Hazard-2: a late ``failed`` must not downgrade ``cancelled``) — the
        UPDATE is then a no-op. Audited only when the row changed; ``succeeded`` also
        writes ``outcome``; any terminal change closes the run's open waits — its pending
        approvals in THIS transaction (#2111), its login waits after it (#1616)."""
        finished = self._now() if status in _RUN_TERMINAL_STATUSES else None
        with self._conn() as c:
            cur = self._exec(
                c,
                "UPDATE runs SET status=%s, finished_at=%s, outputs_json=%s, error=%s "
                "WHERE run_id=%s AND (status NOT IN ('succeeded','partially_failed','failed','cancelled','degraded') "
                "OR status=%s)",
                (status, finished,
                 self._json(outputs) if outputs is not None else None,
                 error, run_id, status),
            )
            changed = (cur.rowcount or 0) > 0
            if changed and status == "succeeded":  # AD-S5-4: completed | rejected
                from .run_outcome import record_outcome
                record_outcome(self, c, run_id, outputs)
            closed = close_open_approvals(self, c, run_id, status) if changed and finished else []
        if changed:
            self.audit(run_id=run_id, event_type=f"run.{status}",
                       payload={"error": error} if error else {})
            if finished:  # the status write already landed (never undone by its waits)
                after_run_finished(self, run_id, status, closed)

    def reap_stale_runs(self, *, stale_seconds: int) -> list[str]:
        """Backstop sweep: fail runs stuck in a NON-terminal status way past any
        legitimate duration. A run whose Temporal workflow died/was lost (worker crash,
        Postgres restart mid-run, an orphaned execution) leaves the DB row at 'running'
        FOREVER — never findable as 'done' and cluttering history (runs stuck 'running'
        6+ days on the live cluster). This fails any run still non-terminal whose
        ``started_at`` is older than ``stale_seconds`` (set GENEROUSLY — well beyond the
        worst real run — so a live run is never reaped). A PARKED run (``_RUN_PARKED_STATUSES``)
        waits for a person, not a worker — never reaped. Respects the terminal-status guard
        in ``set_run_status``; idempotent. → the reaped run ids (for the G-8 alerts)."""
        cutoff = self._now() - timedelta(seconds=stale_seconds)
        with self._conn() as c:
            rows = self._fetchall(c, "SELECT run_id FROM runs WHERE status <> ALL(%s) "
                                  "AND started_at IS NOT NULL AND started_at < %s",
                                  (list(_RUN_TERMINAL_STATUSES + _RUN_PARKED_STATUSES), cutoff))
        ids = [r["run_id"] for r in (rows or [])]
        hrs = max(1, stale_seconds // 3600)
        for rid in ids:
            self.set_run_status(
                rid, "failed",
                error=(f"{REAPED_ERROR_PREFIX} (no terminal result after {hrs}h; the "
                       "workflow worker likely died mid-run). Re-run to retry."))
        if ids:
            logger.warning("reaped %d stale non-terminal run(s) older than %ss", len(ids), stale_seconds)
        return ids

    def get_run(self, run_id: str) -> dict | None:
        with self._conn() as c:
            row = self._fetchone(c, "SELECT r.*, w.name AS workflow_name FROM runs r LEFT JOIN "
                                 "workflows w ON r.workflow_id = w.id WHERE r.run_id=%s", (run_id,))
        return self._row(row, json_cols=["inputs_json", "outputs_json"])

    def _run_tenant(self, run_id: str) -> str | None:
        """Resolve a run's tenant (chain) for SSE envelope tagging — cheap single
        column read of the SoT ``runs.tenant_id``. Returns ``None`` when the run is
        unknown or has no chain (legacy/untagged → event visible to all). Never
        raises (best-effort tag on a best-effort fan-out)."""
        try:
            with self._conn() as c:
                row = self._fetchone(
                    c, "SELECT tenant_id FROM runs WHERE run_id=%s", (run_id,))
        except Exception:  # noqa: BLE001 — tagging is best-effort; DB hiccup must
            # not break the audit fan-out (the audit row is already committed).
            return None
        if not row:
            return None
        rd = dict(row)
        tid = rd.get("tenant_id")
        return tid or None

    def list_runs(self, page: int = 1, page_size: int = 20,
                  tenant_id: str | None = None,
                  initiator: str | None = None) -> tuple[list[dict], int]:
        """Paginated list of runs newest-first → ``(items, total)``.

        Scope (hard isolation): ``tenant_id`` (non-admin reader) scopes to that
        tenant's runs PLUS legacy un-stamped runs (``tenant_id`` NULL/'' — pre-tenant
        runs, visible to all). ``initiator`` (security fix: per-user run history)
        further scopes to runs STARTED BY that user — so a non-admin's history list
        shows only their OWN runs, never a co-tenant user's (cross-user leak). Both
        are baked into ``from_where`` so they scope the COUNT and the page query;
        page slice + ``total`` stay EXACT post-filter. ``tenant_id=None`` AND
        ``initiator=None`` (admin) → all runs, all tenants, all users. Bound as TEXT."""
        from ._store_base import paginate_query
        clauses: list[str] = []
        params: list[Any] = []
        # NOTE: every predicate column MUST be table-qualified with ``r.`` — the
        # LEFT JOIN below brings in ``workflows`` which ALSO has ``tenant_id`` (and
        # other overlapping names), so an unqualified ``tenant_id``/``initiator``
        # would be an AMBIGUOUS column reference and Postgres would error out.
        if tenant_id is not None:
            clauses.append("(r.tenant_id = ? OR r.tenant_id IS NULL OR r.tenant_id = '')")
            params.append(tenant_id)
        if initiator is not None:  # + unattended runs of their workflows (``run_owner``)
            from .run_owner import NON_PERSON_INITIATORS as idle
            clauses.append("(r.initiator = ? OR (COALESCE(TRIM(r.initiator), '') = ANY(?) AND "
                           "COALESCE(NULLIF(w.owner_sub, ''), w.created_by) = ?))")
            params += [initiator, sorted(idle), initiator]
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        # LEFT JOIN workflows so the list carries the human-readable workflow NAME
        # (single source of truth — the same name shown on the Workflows catalog +
        # Teams). LEFT (not INNER) keeps orphan runs visible when their workflow was
        # deleted: ``workflow_name`` is then NULL and the UI falls back to the id.
        # ``r.*`` keeps every existing run column; ``w.name AS workflow_name`` and
        # ``w.created_by AS workflow_created_by`` are the only added projections — the
        # workflow author/owner, distinct from ``r.initiator`` (who actually ran it).
        # No collision: runs has neither ``workflow_name`` nor ``workflow_created_by``.
        rows, total = paginate_query(
            self, select_cols="r.*, w.name AS workflow_name, w.created_by AS workflow_created_by",
            from_where=f"FROM runs r LEFT JOIN workflows w ON r.workflow_id = w.id{where}",
            order_by="ORDER BY r.started_at DESC", tiebreak="r.run_id DESC", page=page,
            page_size=page_size, params=params)
        items = [self._row(r, json_cols=["inputs_json", "outputs_json"]) for r in rows]
        return items, total

    def workflow_names_by_session(self, session_ids: list[str]) -> dict[str, str]:
        """Map ``activated_by_session`` → published ``workflows.name`` for the given
        sessions (single source of truth for the activated-team display name — the
        same human name shown on Runs and the Workflows catalog).

        Returns only NON-archived workflows; sessions with no live workflow (never
        activated, or archived) are simply absent from the dict so the caller keeps
        its own fallback name. One round-trip via ``= ANY(?)`` (psycopg adapts the
        Python list to a Postgres array). Empty input → empty dict (no query)."""
        if not session_ids:
            return {}
        with self._conn() as con:
            rows = self._fetchall(
                con,
                "SELECT activated_by_session, name FROM workflows "
                "WHERE activated_by_session = ANY(?) AND status <> 'archived'",
                (list(session_ids),),
            )
        return {r["activated_by_session"]: r["name"] for r in rows}

    # ── Steps ───────────────────────────────────────────────────────────
    def step_started(self, run_id: str, step_id: str, step_type: str) -> int:
        """Create (or, on a Temporal at-least-once retry, REUSE) the step row.

        MR-F / P1-8: an ``@activity.defn`` runs AT LEAST ONCE — a transient
        failure after this row committed but before the activity's success was
        recorded makes Temporal RETRY the whole activity, re-running this method.
        A plain ``INSERT`` then created a PHANTOM DUPLICATE row (and for an
        approval step, a duplicate ``create_approval`` / pending approval rode
        along). With the UNIQUE(run_id, step_id) idempotency key (migration
        ``run_steps_unique``) this UPSERTs: a retried creation hits the conflict
        and the no-op ``DO UPDATE`` (re-asserting step_type) re-affects the row so
        ``RETURNING id`` returns the EXISTING canonical id — no phantom row.

        The ``step.started`` audit event is emitted only on the FIRST insert — we
        detect insert-vs-conflict with Postgres's ``(xmax = 0)`` flag (true only on
        a genuine INSERT, false on a conflict→UPDATE) — so a retry doesn't
        double-audit; this keeps the audit log a faithful one-event-per-step
        record. (The no-phantom-row guarantee is independent of this detection: it
        is enforced by the UNIQUE(run_id, step_id) constraint + ON CONFLICT.)"""
        with self._conn() as c:
            cur = self._exec(
                c,
                "INSERT INTO run_steps (run_id, step_id, step_type, status, started_at, tenant_id) "
                f"VALUES (%s,%s,%s,%s,%s,{_tsql('runs', 'run_id')}) "  # TD-1207: the run's tenant
                "ON CONFLICT (run_id, step_id) DO UPDATE SET step_type = EXCLUDED.step_type "
                "RETURNING id, (xmax = 0) AS inserted",
                (run_id, step_id, step_type, "running", self._now(), *_tparams(None, run_id)),
            )
            row = cur.fetchone()
            sid = row["id"]
            # ``xmax = 0`` is Postgres's reliable "this row was INSERTed (not
            # UPDATEd) by THIS statement" signal — true only on a genuine insert,
            # false on a conflict→update (the retry). Audit only the first insert.
            inserted = bool(row.get("inserted", True))
        if inserted:
            self.audit(run_id=run_id, event_type="step.started",
                       payload={"step_id": step_id, "step_type": step_type})
        return sid

    def step_finished(self, sid: int, status: str, outputs: dict | None = None,
                      error: str | None = None, inputs: dict | None = None,
                      log: list | dict | None = None) -> None:
        # ONE cohesive per-step record: the RESOLVED inputs (the ${ref} values
        # pulled from the run blackboard = upstream workers' outputs), the outputs,
        # and the per-op execution trace are written together in this single UPDATE
        # so a run_steps row IS the complete record of the step (resolve inputs ←
        # upstream → run → write {inputs, outputs, log}). inputs/log are nullable —
        # legacy rows + non-recording paths leave them NULL and the API surfaces the
        # existing "no input" / empty-log state.
        with self._conn() as c:
            self._exec(
                c,
                "UPDATE run_steps SET status=%s, finished_at=%s, outputs_json=%s, "
                "inputs_json=%s, log_json=%s, error=%s WHERE id=%s",
                (status, self._now(),
                 self._json(outputs) if outputs is not None else None,
                 self._json(inputs) if inputs is not None else None,
                 self._json(log) if log is not None else None,
                 error, sid),
            )
            row = self._fetchone(c, "SELECT run_id, step_id FROM run_steps WHERE id=%s", (sid,))
        if row:
            self.audit(run_id=row["run_id"], event_type=f"step.{status}",
                       payload={"step_id": row["step_id"], "error": error})

    def list_steps(self, run_id: str) -> list[dict]:
        with self._conn() as c:
            rows = self._fetchall(c, "SELECT * FROM run_steps WHERE run_id=%s ORDER BY id",
                                  (run_id,))
        return [self._row(r, json_cols=["outputs_json", "inputs_json", "log_json"]) for r in rows]

    # ── Approvals ───────────────────────────────────────────────────────
    def create_approval(self, run_id: str, step_id: str, approver_role: str | None,
                        payload: dict, *, required_approvers: int = 1,
                        escalated: bool = False, amount: float | None = None,
                        assigned_sub: str | None = None) -> str:
        # Stamp the tenant from the parent run's chain at write time (hard isolation
        # boundary for the /inbox read; NULL = legacy, visible to all; ``migrations/
        # approvals_tenant.py``). ``assigned_sub`` (ams-w1 R-9): the ONE decider.
        #
        # Quorum/escalation: keyword-only params default to the legacy single-approver
        # behaviour (positional callers unchanged); ``required_approvers`` floored at 1.
        approval_id = f"appr_{uuid.uuid4().hex[:16]}"
        tenant_id = self._run_tenant(run_id)
        required = max(1, int(required_approvers))
        # MR-F / P1-8 (P2): the partial UNIQUE(run_id, step_id) WHERE
        # status='pending' index (migration ``approvals_pending_unique``) is the
        # data-layer idempotency key. ``ON CONFLICT (run_id, step_id) WHERE
        # status='pending' DO NOTHING`` makes a CONCURRENT duplicate pending insert
        # a transaction-safe no-op (instead of a UniqueViolation that would abort
        # the txn) — closing the find_open_approval→create_approval TOCTOU. We
        # detect the conflict via ``RETURNING`` (no row → the insert was skipped)
        # and fall back to the existing pending approval for the step.
        with self._conn() as c:
            cur = self._exec(
                c,
                "INSERT INTO approvals (approval_id, run_id, step_id, approver_role, status, "
                "payload_json, created_at, tenant_id, required_approvers, escalated, amount, "
                "signatures_json, assigned_sub) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (run_id, step_id) WHERE status='pending' DO NOTHING "
                "RETURNING approval_id",
                (approval_id, run_id, step_id, approver_role, "pending",
                 self._json(payload), self._now(), tenant_id,
                 required, bool(escalated), amount, self._json([]), assigned_sub or None),
            )
            inserted = cur.fetchone()
        if inserted is None:
            # MR-L / P1-8: the INSERT was ON-CONFLICT-SKIPPED — a concurrent attempt
            # already created the pending approval. Return the EXISTING id with NO
            # second ``approval.created`` audit (the old code unconditionally
            # audited the never-inserted ``approval_id`` → a PHANTOM audit for a row
            # that does not exist). Fall back to include_terminal only in the
            # (unexpected) vanished-row race where the conflicting pending row was
            # already decided terminal between the conflict and our re-find.
            existing = self.find_open_approval(run_id, step_id)
            if existing is None:
                existing = self.find_open_approval(run_id, step_id, include_terminal=True)
            if existing:
                return existing["approval_id"]
            # No row found at all (a deeper race): nothing was inserted and nothing
            # exists to reuse — return our id WITHOUT auditing a phantom create.
            return approval_id
        # Genuine insert → audit exactly once for the row that really exists.
        self.audit(run_id=run_id, event_type="approval.created",
                   payload={"approval_id": approval_id, "step_id": step_id,
                            "role": approver_role, "required_approvers": required,
                            "escalated": bool(escalated), "amount": amount,
                            "assigned_sub": assigned_sub or None})
        return approval_id

    def find_open_approval(self, run_id: str, step_id: str,
                           include_terminal: bool = False) -> dict | None:
        """Return the existing approval for a step (to REUSE on a retry), or None.

        MR-F / P1-8: ``step_started`` is now idempotent (UPSERT) under a Temporal
        at-least-once retry, but ``create_approval`` mints a fresh ``approval_id``
        every call — so a retried ``record_*_approval_step`` activity would still
        create a SECOND approval for the same step (a phantom the operator must
        also clear). The approval-creation activities call this FIRST and REUSE the
        existing row instead of minting a duplicate.

        ``include_terminal=False`` (default) → most-recent ``pending`` approval:
        the human-wait path reuses an outstanding request. ``include_terminal=True``
        → most-recent approval of ANY status: the auto-skip / auto-approve paths
        decide the approval terminal IN the same activity, so on a retry the prior
        approval is already terminal and must still be reused (not re-minted)."""
        status_clause = "" if include_terminal else "AND status='pending' "
        with self._conn() as c:
            row = self._fetchone(
                c,
                "SELECT * FROM approvals WHERE run_id=%s AND step_id=%s "
                f"{status_clause}ORDER BY created_at DESC, approval_id DESC LIMIT 1",
                (run_id, step_id),
            )
        return self._approval_view(
            self._row(row, json_cols=["payload_json", "signatures_json"]))

    def mark_signal_delivered(self, approval_id: str) -> None:
        """Record that the terminal approve signal reached the run's durable
        workflow (MR-L / P1-7): set ``signal_delivered_at`` = now and clear
        ``signal_pending``. Idempotent — re-marking a delivered row is a harmless
        re-write. Binds a real BOOLEAN (not ``0``) for the Postgres column."""
        with self._conn() as c:
            self._exec(
                c,
                "UPDATE approvals SET signal_delivered_at=%s, signal_pending=%s "
                "WHERE approval_id=%s",
                (self._now(), False, approval_id),
            )

    def mark_signal_pending(self, approval_id: str, error: str | None = None) -> None:
        """Queue a terminal approval for signal RE-DELIVERY (MR-L / P1-7): the DB
        decision is terminal but the durable approve-signal delivery FAILED, so set
        ``signal_pending`` TRUE for the background reconciler to find and retry.
        Binds a real BOOLEAN (not ``1``) for the Postgres column. ``error`` is
        accepted for caller symmetry / future audit detail but not persisted on the
        row (the reconciler only needs the flag)."""
        with self._conn() as c:
            self._exec(
                c,
                "UPDATE approvals SET signal_pending=%s WHERE approval_id=%s",
                (True, approval_id),
            )

    def list_pending_signal_approvals(self, limit: int = 100) -> list[dict]:
        """Return the terminal approvals whose durable signal is still outstanding
        (``signal_pending`` AND status terminal) for the reconciler to re-deliver
        (MR-L / P1-7). Bounded by ``limit`` so one sweep never reads an unbounded
        set; the partial ``WHERE signal_pending`` index keeps the scan cheap."""
        with self._conn() as c:
            rows = self._fetchall(
                c,
                "SELECT * FROM approvals WHERE signal_pending "
                "AND status IN ('approved','rejected') "
                "ORDER BY created_at ASC LIMIT %s",
                (int(limit),),
            )
        return [self._approval_view(
            self._row(r, json_cols=["payload_json", "signatures_json"])) for r in rows]

    def decide_approval(self, approval_id: str, status: str, decided_by: str,
                        comment: str | None = None) -> dict | None:
        """Record one approver's decision; quorum-aware SINGLE source of terminal
        truth.

        Atomic: the read-modify-write of ``signatures_json`` + ``status`` happens
        inside ONE transaction under a ``SELECT ... FOR UPDATE`` row lock, so two
        concurrent approves can never both flip the row terminal or double-count.

        Terminal rules (SDD §D-2):
          * ``reject`` → append signature, status=``rejected`` → TERMINAL.
          * ``approve`` by a NEW distinct approver → append; if distinct-approve
            count ≥ ``required_approvers`` → status=``approved`` TERMINAL, else
            status stays ``pending`` (NON-terminal, k/N).
          * ``approve`` by an approver who already signed → no-op (idempotent),
            NON-terminal.
          * decide on an ALREADY-terminal row (the row was already approved/
            rejected, e.g. a concurrent request that passed an out-of-transaction
            pre-check, or a human decide on a policy-auto-approved approval) → hard
            no-op: nothing is appended and ``terminal`` is False, so the run is
            NEVER signalled/resumed a second time.

        Returns the approval dict PLUS ``terminal: bool`` (the SIGNAL-GATING flag:
        True ONLY when THIS call transitioned the row terminal → caller must signal
        exactly once), ``settled: bool`` (row-state: is the approval finished),
        ``approvals: int`` (distinct approves so far), ``required: int``. Back-compat
        fields (``run_id``/``status``/…) are preserved."""
        if status not in ("approved", "rejected"):
            raise ValueError("status must be approved or rejected")
        with self._conn() as c:
            row = self._fetchone(
                c, "SELECT * FROM approvals WHERE approval_id=%s FOR UPDATE",
                (approval_id,))
            if row is None:
                return None
            cur = self._row(row, json_cols=["payload_json", "signatures_json"])
            transitioned_terminal, audit_event, blocked = self._apply_decision(
                c, approval_id, cur, status, decided_by, comment)
            final = self._fetchone(
                c, "SELECT * FROM approvals WHERE approval_id=%s", (approval_id,))
        return self._finalize_decision(final, approval_id, decided_by, comment,
                                       audit_event, transitioned_terminal, blocked)

    def get_approval(self, approval_id: str) -> dict | None:
        with self._conn() as c:
            row = self._fetchone(c, "SELECT * FROM approvals WHERE approval_id=%s",
                                 (approval_id,))
        return self._approval_view(self._row(row, json_cols=["payload_json", "signatures_json"]))

    def list_approvals(self, status: str | None = None, run_id: str | None = None,
                       tenant_id: str | None = None) -> list[dict]:
        """List approvals. When ``tenant_id`` is given (a non-admin reader),
        return ONLY that tenant's approvals plus legacy NULL/'' rows (runs with no
        chain — cannot be isolated), never another tenant's. ``tenant_id=None``
        (admin or run-scoped internal call) returns all matching rows. Newest first by
        ``COALESCE(surfaced_at, created_at)``: a ``single_card`` hand that kept a card
        pushes it up (#2259)."""
        sql = "SELECT * FROM approvals"
        clauses, params = [], []
        if status:
            clauses.append("status=%s")
            params.append(status)
        if run_id:
            clauses.append("run_id=%s")
            params.append(run_id)
        if tenant_id is not None:
            clauses.append("(tenant_id=%s OR tenant_id IS NULL OR tenant_id='')")
            params.append(tenant_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY COALESCE(surfaced_at, created_at) DESC"
        with self._conn() as c:
            rows = self._fetchall(c, sql, tuple(params))
        return [self._approval_view(self._row(r, json_cols=["payload_json", "signatures_json"]))
                for r in rows]

    # ── Approval quorum helpers (shared logic; see compute_decision) ─────
    def _apply_decision(self, c, approval_id: str, current: dict, status: str,
                        decided_by: str, comment: str | None) -> tuple[bool, str | None, Any]:
        """Apply the quorum state machine to a row already locked FOR UPDATE.

        Persists the new signatures + status in the same transaction. Returns
        ``(terminal, audit_event, blocked)``: ``audit_event`` is the event_type and ``blocked``
        the scan-block event (#2352) to emit AFTER commit (None for an idempotent no-op)."""
        now = self._now()
        now_iso = now.isoformat() if hasattr(now, "isoformat") else str(now)
        outcome = compute_decision(
            current.get("signatures", []) or [],
            current.get("required_approvers", 1), status, decided_by, comment,
            now_iso, current_status=current.get("status", "pending"),
        )
        if outcome["no_op"]:
            return False, None, None
        # Single guarded UPDATE; the FOR UPDATE lock already serializes writers.
        self._exec(
            c, "UPDATE approvals SET status=%s, signatures_json=%s, decided_by=%s, "
            "decided_at=%s, comment=%s WHERE approval_id=%s",
            (outcome["status"], self._json(outcome["signatures"]),
             decided_by, now, comment, approval_id),
        )
        terminal = outcome["terminal"]
        blocked = block_on_rejection(self, c, current, outcome, decided_by, comment)
        return terminal, f"approval.{outcome['status']}" if terminal else "approval.signed", blocked

    def _finalize_decision(self, final_row, approval_id: str, decided_by: str,
                           comment: str | None, audit_event: str | None,
                           transitioned_terminal: bool, blocked: Any = None) -> dict | None:
        """Build the return dict (+ terminal/approvals/required) and audit.

        ``terminal`` in the returned dict is the SIGNAL-GATING flag: it is True
        ONLY when THIS decision caused the terminal transition (quorum reached or
        rejected for the first time) and the caller must therefore signal the run
        EXACTLY once. A re-decide of an already-terminal approval (or a partial
        approve) returns ``terminal=False`` so the run is never resumed twice.
        ``settled`` carries the row-state (is the approval finished, for display)
        so get/list semantics are unchanged."""
        emit_scan_block(self, blocked)  # #2352 P2-6: the decision committed before this point
        result = self._approval_view(
            self._row(final_row, json_cols=["payload_json", "signatures_json"]))
        if result is None:
            return None
        result["settled"] = result.get("terminal", False)
        result["terminal"] = bool(transitioned_terminal)
        if audit_event:
            self.audit(run_id=result.get("run_id"), actor=decided_by,
                       event_type=audit_event,
                       payload={"approval_id": approval_id, "comment": comment,
                                "approvals": result["approvals"],
                                "required": result["required"]})
        return result

    @staticmethod
    def _approval_view(row: dict | None) -> dict | None:
        """Augment a raw approval dict with derived quorum fields the contract
        promises everywhere an approval is exposed (get/list/decide): ``terminal``,
        ``approvals`` (distinct approves), ``required``, ``escalated``, ``amount``,
        ``signatures``. Tolerant of legacy rows missing the new columns."""
        if row is None:
            return None
        sigs = row.get("signatures") or []
        required = max(1, int(row.get("required_approvers") or 1))
        approvals = len(_distinct_approvers(sigs))
        row["signatures"] = sigs
        row["required"] = row["required_approvers"] = required
        _server_only(row)  # R-6 file refs never leave the server
        row["approvals"] = approvals
        row["escalated"] = bool(row.get("escalated") or False)
        amt = row.get("amount")
        row["amount"] = float(amt) if amt is not None else None
        row["terminal"] = row.get("status") in _TERMINAL_STATUSES
        return row

    # ── Audit ───────────────────────────────────────────────────────────
    def audit(self, *, event_type: str, payload: dict | None = None,
              run_id: str | None = None, actor: str | None = None,
              tenant_id: str = "") -> None:
        with self._conn() as c:
            self._exec(
                c,
                "INSERT INTO audit_events (run_id, actor, event_type, payload_json, created_at, tenant_id) "
                f"VALUES (%s,%s,%s,%s,%s,{_tsql('runs', 'run_id')})",  # explicit → run's → head office
                (run_id, actor, event_type, self._json(payload or {}), self._now(), *_tparams(tenant_id, run_id)),
            )
        from services.api.run_frames import RunFrameInvalid, publish_run_event
        try:
            from services.api.sse_bus import TOPIC_APPROVALS_GLOBAL, TOPIC_RUNS_GLOBAL, sse_bus
            data = dict(payload or {})
            if actor:
                data.setdefault("actor", actor)
            # Tenant tag for the global-firehose drain filter: prefer the explicit
            # tenant_id passed in, else resolve the owning run's chain. A blank
            # tenant is left unset → the event is treated as legacy/system and is
            # visible to all subscribers (cannot be isolated). The run-scoped topic
            # is already gated at subscribe time (require_run_access) but we tag it
            # too for consistency + defense-in-depth on Last-Event-ID replay.
            sse_tenant = tenant_id or (self._run_tenant(run_id) if run_id else None)
            if run_id:  # map_item / awaiting_login / run_result: contract-checked frame
                data = publish_run_event(run_id, event_type, data, tenant=sse_tenant)
            if event_type.startswith("run."):
                sse_bus.publish_sync(TOPIC_RUNS_GLOBAL, event_type, data,
                                     run_id=run_id, tenant=sse_tenant)
            elif event_type.startswith("approval."):
                sse_bus.publish_sync(TOPIC_APPROVALS_GLOBAL, event_type, data,
                                     run_id=run_id, tenant=sse_tenant)
        except RunFrameInvalid:
            raise  # an emitter bug: fail loud (the audit row is already committed)
        except Exception as exc:
            # SSE fan-out is best-effort; log so a broken bus is observable.
            logger.debug("audit SSE publish failed (event=%s): %s", event_type, exc)

    def list_audit(self, run_id: str | None = None, page: int = 1,
                   page_size: int = 20, tenant_id: str | None = None) -> tuple[list[dict], int]:
        """Paginated list of audit events newest-first → ``(items, total)``.

        Tenant scope (hard isolation): when ``tenant_id`` is given (a non-admin reader),
        return ONLY that tenant's events (TD-1207: no '' rows; system ones are the head office's). The
        ``run_id`` + tenant predicates are baked into ``from_where`` so they scope
        BOTH the COUNT (``total``) and the page query. ``tenant_id=None`` (admin)
        returns all."""
        from ._store_base import paginate_query
        clauses: list[str] = []
        params: list[Any] = []
        if run_id:
            clauses.append("run_id=?")
            params.append(run_id)
        if tenant_id is not None:
            clauses.append("tenant_id=?")
            params.append(tenant_id)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        rows, total = paginate_query(
            self, select_cols="*", from_where=f"FROM audit_events{where}",
            order_by="ORDER BY id DESC", tiebreak="id DESC", page=page, page_size=page_size, params=params)
        items = [self._row(r, json_cols=["payload_json"]) for r in rows]
        return items, total

    def list_audit_for_run(self, run_id: str, limit: int = 500) -> list[dict]:
        """ALL audit events for a single run, newest-first (NOT a UI page).

        Run-detail + the narrative idempotency check need the full per-run log,
        not a paginated slice — a run's audit log is bounded, so a plain
        ``limit``-capped list (no COUNT, no offset) is the right primitive. Kept
        separate from the paginated ``list_audit`` so the two concerns don't
        couple (page pages vs. full run log)."""
        with self._conn() as c:
            rows = self._fetchall(
                c, "SELECT * FROM audit_events WHERE run_id=%s ORDER BY id DESC LIMIT %s",
                (run_id, limit))
        return [self._row(r, json_cols=["payload_json"]) for r in rows]

    # ── Artifacts ───────────────────────────────────────────────────────
    def add_artifact(self, run_id: str, name: str, path: str,
                     content_type: str | None = None, size_bytes: int | None = None) -> int:
        with self._conn() as c:
            cur = self._exec(
                c,
                "INSERT INTO artifacts (run_id, name, path, content_type, size_bytes, "
                "created_at) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
                (run_id, name, path, content_type, size_bytes, self._now()),
            )
            aid = cur.fetchone()["id"]
        self.audit(run_id=run_id, event_type="artifact.created",
                   payload={"name": name, "path": path, "size_bytes": size_bytes})
        return aid

    def list_artifacts(self, run_id: str) -> list[dict]:
        with self._conn() as c:
            rows = self._fetchall(c, "SELECT * FROM artifacts WHERE run_id=%s ORDER BY id",
                                  (run_id,))
        return [self._row(r) for r in rows]

    def get_artifact(self, artifact_id: int) -> dict | None:
        with self._conn() as c:
            row = self._fetchone(c, "SELECT * FROM artifacts WHERE id=%s", (artifact_id,))
        return self._row(row)

    # ── Row mapping ─────────────────────────────────────────────────────
    def _row(self, row: Any, json_cols: list[str] | None = None) -> dict | None:
        if row is None:
            return None
        out = dict(row)
        for col in json_cols or []:
            if col in out and out[col] is not None:
                parsed_key = col[:-5] if col.endswith("_json") else col
                val = out[col]
                if isinstance(val, str):
                    try:
                        out[parsed_key] = json.loads(val)
                    except (json.JSONDecodeError, TypeError):
                        pass
                else:
                    out[parsed_key] = val
        for k, v in list(out.items()):
            if isinstance(v, datetime):
                out[k] = v.isoformat()
        return out


def _row_to_dict(row: Any, json_cols: list[str] | None = None) -> dict | None:
    """Back-compat free function (used by app.py)."""
    if row is None:
        return None
    out = dict(row)
    for col in json_cols or []:
        if col in out and isinstance(out[col], str):
            try:
                parsed_key = col[:-5] if col.endswith("_json") else col
                out[parsed_key] = json.loads(out[col])
            except (json.JSONDecodeError, TypeError):
                pass
    return out
