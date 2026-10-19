"""Process-level once-guard for the schema apply — keeps DDL out of the request path.

THE PROBLEM
===========
``PgStore.__init__`` called ``migrations.apply(conn)`` on EVERY construction, and
``Store()`` is constructed per-request / per-call in ~11 places (the worst being
``services/runtime/ai/audit.py``, which builds one per LLM invocation). So a
*request* could run the full idempotent DDL sweep: hundreds of ``ADD COLUMN IF NOT
EXISTS`` / ``ALTER TABLE … ENABLE ROW LEVEL SECURITY`` / ``CREATE INDEX IF NOT
EXISTS`` statements. Those take ``AccessExclusiveLock`` **even when they change
nothing**, so a concurrent reader holding row locks made the re-migration wait on
``lock_timeout`` — observed as a 60 s stall + error on a live KB chat turn (the
same incident that motivated the ``knowledge_policy_kb.schema_complete``
fast-path, which is kept as defense in depth).

THE GUARD
=========
``apply`` is now run at most ONCE per process per DSN. The first ``PgStore(dsn)``
migrates; every later one for the same DSN is a no-op that opens **no connection
at all** (``ensure_schema`` takes a connection *factory* and only calls it when the
apply is actually needed, so the pool acquire leaves the hot path too).

Deliberate properties:

* **Keyed by DSN, not global.** The pytest PG harness clones a fresh database per
  test, so each clone has a distinct DSN and still migrates. A per-DSN
  ``threading.Lock`` (not one global lock) means a slow migrate for DSN A never
  head-of-line-blocks a ``Store`` construction for DSN B.
* **Failure is NOT cached.** The DSN is marked applied only after ``apply``
  returns; an exception propagates to the caller and the next construction
  retries. Caching a failure would turn one transient DDL error into a
  permanently half-migrated process.
* **Per PROCESS, by design.** A schema change deployed while a pod is running is
  picked up when the new pod starts — which matches the deploy model: the
  ``services.runtime.migrate`` gate runs the full fresh-DB-capable sequence
  *before* the new pods roll, and every pod then boots a fresh process.
* **``migrations.apply`` itself is untouched.** It stays unguarded and keeps its
  advisory-lock + ``lock_timeout`` logic, because ``migrate.py`` and the test
  harness deliberately call it TWICE per DSN (a fresh/empty DB cannot migrate in
  one pass — the guarded tenant/FK augmentation needs the phase3/phase4b tables
  created between the passes). Guarding ``apply`` directly would silently turn
  that required second pass into a no-op and leave a fresh DB missing the
  ``tenant_id`` columns whose absence is a P0 cross-tenant leak.
"""
from __future__ import annotations

import logging
import threading
from contextlib import nullcontext
from typing import Any, Callable, ContextManager, Iterator

logger = logging.getLogger("agentos.runtime.migrations.guard")

# DSNs whose schema apply COMPLETED in this process. Never logged (credentials).
_applied: set[str] = set()
# One lock per DSN so concurrent first-constructions of the same DSN serialize
# while a different DSN proceeds freely. Guarded by ``_registry_lock``.
_dsn_locks: dict[str, threading.Lock] = {}
_registry_lock = threading.Lock()

ConnFactory = Callable[[], ContextManager[Any]]


def schema_applied(dsn: str) -> bool:
    """True when the schema apply already completed for ``dsn`` in THIS process."""
    return (dsn or "") in _applied


def reset_applied_cache() -> None:
    """Forget every cached apply (test seam).

    Tests that assert on migration behaviour — or that rebuild a database under a
    DSN this process already migrated — call this so the next construction
    migrates again."""
    with _registry_lock:
        _applied.clear()
        _dsn_locks.clear()


def mark_applied(dsn: str) -> None:
    """Record ``dsn`` as already-migrated WITHOUT running the apply (test seam).

    The counterpart to :func:`reset_applied_cache`, for exactly one situation: the
    pytest PG harness creates each test database with
    ``CREATE DATABASE … TEMPLATE <migrated-template>``, so a clone is a byte-copy of
    a database the harness already migrated with the full production sequence.
    Re-running the idempotent DDL sweep on it changes nothing.

    Why it matters (TD-0511): because the harness hands every test a FRESH clone
    DSN, the per-DSN guard above never hits, so that redundant sweep was paid on
    EVERY test — measured at ~38 connections per test. At ~175 new connections per
    second the macOS Docker Desktop published-port proxy stops completing libpq
    handshakes, producing ~1.9k ``OperationalError: … server closed the connection
    unexpectedly`` in a single ``pytest services -n 4`` run (no server-side error,
    only ~11/100 backends in use).

    Nothing in production calls this; the guard's production contract is unchanged
    — the first ``PgStore(dsn)`` in a process still migrates.
    """
    if dsn:
        with _registry_lock:
            _applied.add(dsn)


def _lock_for(key: str) -> threading.Lock:
    with _registry_lock:
        lock = _dsn_locks.get(key)
        if lock is None:
            lock = _dsn_locks[key] = threading.Lock()
        return lock


def _run_guarded(dsn: str, open_conn: ConnFactory, lock_wait_seconds: int) -> bool:
    """Run ``migrations.apply`` for ``dsn`` unless it already ran. Returns whether
    it ran. Double-checked under the per-DSN lock, so two threads racing the first
    construction produce exactly ONE apply."""
    key = dsn or ""
    if key in _applied:
        return False
    with _lock_for(key):
        if key in _applied:  # another thread migrated while we waited
            return False
        # Resolved through the PACKAGE namespace at call time, so a test that
        # monkeypatches ``migrations.apply`` (the spy) observes this call.
        from . import apply as apply_schema

        with open_conn() as conn:
            apply_schema(conn, lock_wait_seconds=lock_wait_seconds)
        # Mark applied ONLY on success — a raised exception leaves the DSN unmarked
        # so the next construction retries instead of trusting a failed migrate.
        _applied.add(key)
        return True


def apply_once(conn: Any, dsn: str, *, lock_wait_seconds: int = 120) -> bool:
    """``migrations.apply(conn)`` guarded to once-per-process-per-``dsn``.

    For callers that ALREADY hold a connection. Returns True if the apply ran,
    False if it was skipped as already applied."""
    def _factory() -> ContextManager[Any]:
        return nullcontext(conn)

    return _run_guarded(dsn, _factory, lock_wait_seconds)


def ensure_schema(dsn: str, conn_factory: ConnFactory, *, lock_wait_seconds: int = 120) -> bool:
    """Same guard, but opens a connection ONLY when the apply is needed.

    ``conn_factory`` is a zero-arg callable returning a connection context manager
    (``PgStore._conn``). This is what ``PgStore.__init__`` uses, so the steady-state
    construction cost is a set lookup — no DDL and no connection acquire."""
    return _run_guarded(dsn, conn_factory, lock_wait_seconds)


__all__ = [
    "ConnFactory",
    "apply_once",
    "ensure_schema",
    "mark_applied",
    "reset_applied_cache",
    "schema_applied",
]
