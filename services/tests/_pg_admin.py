"""One long-lived admin connection + clone lifecycle for the PG-only test harness.

WHY THIS MODULE EXISTS (TD-0511)
================================
The autouse per-test isolation fixture used to open **four short-lived admin
connections per test**: one for the template check (``_flip_ensure_template``), one
for ``CREATE DATABASE … TEMPLATE``, and two more for teardown
(``pg_terminate_backend`` then ``DROP DATABASE``). Measured on a 929-test batch:
**4.01 admin connections per test**, i.e. ~45 000 TCP handshakes against the
Docker-published port ``127.0.0.1:5434`` over a full ~11 200-test run.

On macOS + Docker Desktop the published-port proxy collapses under that connection
*rate*: it accepts the TCP connection and then closes it during the libpq startup
handshake. libpq reports

    psycopg.OperationalError: connection failed: connection to server at
    "127.0.0.1", port 5434 failed: server closed the connection unexpectedly

A full ``pytest services -n 4`` produced **1964** of those, every single one at
connection-establishment time (zero mid-query ``consuming input failed`` drops).
It is NOT a crash and NOT ``max_connections``: peak concurrent backends measured
11 of 100, and the server logs no error — because no backend is ever spawned.

WHAT THIS MODULE CHANGES
========================
Every admin statement now runs on ONE autocommit connection per worker process,
reconnecting transparently if that socket dies. Clone semantics are unchanged:
each test still gets its own ``CREATE DATABASE … TEMPLATE`` clone of the
migrate-once template, still dropped afterwards.

Two correctness fixes ride along, both previously silent:

* ``ensure_template`` now holds the advisory lock **through the migration**. The
  old code released it right after ``CREATE DATABASE`` and migrated afterwards, so
  a second worker could observe "template exists" and clone a *half-migrated*
  template — the source of the ``relation "…" does not exist`` cluster. It also
  verifies ``schema_migrations`` is present, so a template left half-built by a
  crashed run is re-migrated instead of silently reused.
* ``drop_clone`` uses ``DROP DATABASE … WITH (FORCE)`` (PG13+), which evicts
  lingering sessions itself. The old terminate-then-drop pair raced with
  background threads still holding the clone open, the ``DROP`` failed, and the
  exception was swallowed — which is why stale ``agentos_flip_*`` / ``agentos_t_*``
  databases accumulated (82 + 12 left behind by the baseline run alone).
"""
from __future__ import annotations

import re
import threading
from typing import Any, Callable, Iterable

# Advisory-lock id guarding template creation+migration. Unchanged from the
# original inline implementation so a mixed-version run still serialises.
TEMPLATE_LOCK_ID = 811311

_LOCK = threading.RLock()
_CONN: dict[str, Any] = {}
_TEMPLATE_READY: set[str] = set()
# Clones we failed to drop. Surfaced at session end instead of being swallowed, so
# a teardown regression is visible rather than silently leaking databases.
DROP_FAILURES: list[str] = []


def swap_db(dsn: str, db: str) -> str:
    """Point ``dsn`` at database ``db`` on the same server (preserve creds/params)."""
    return re.sub(r"/[^/?]+(\?|$)", "/" + db + r"\1", dsn)


def _retryable() -> tuple[type[BaseException], ...]:
    """Connection-level errors that justify ONE reconnect+retry.

    Deliberately narrow: only a dead/broken admin socket. A genuine SQL error
    (duplicate database, syntax, permission) propagates on the first attempt so
    this harness can never mask a real failure.
    """
    try:
        import psycopg
        return (psycopg.OperationalError, psycopg.InterfaceError)
    except ImportError:  # pragma: no cover — psycopg is a hard harness dependency
        return (OSError,)


def _connection(admin_dsn: str) -> Any:
    con = _CONN.get(admin_dsn)
    if con is not None and not con.closed:
        return con
    import psycopg

    con = psycopg.connect(admin_dsn, autocommit=True)
    _CONN[admin_dsn] = con
    return con


def _discard(admin_dsn: str) -> None:
    con = _CONN.pop(admin_dsn, None)
    if con is None:
        return
    try:
        con.close()
    except Exception:  # noqa: BLE001 — closing a already-broken socket may raise
        pass


def execute(
    admin_dsn: str,
    sql: str,
    params: tuple | None = None,
    *,
    fetch: str = "none",
) -> Any:
    """Run ``sql`` on the shared admin connection. ``fetch`` ∈ none|one|all.

    Reconnects and retries exactly ONCE, and only when the failure is a
    connection-level error (see :func:`_retryable`) — i.e. the harness's own admin
    socket died. Every other error propagates immediately and unchanged.
    """
    with _LOCK:
        last: BaseException | None = None
        for attempt in (1, 2):
            try:
                cur = _connection(admin_dsn).execute(sql, params)
                if fetch == "one":
                    return cur.fetchone()
                if fetch == "all":
                    return cur.fetchall()
                return None
            except _retryable() as exc:
                _discard(admin_dsn)
                last = exc
                if attempt == 2:
                    raise
            except Exception:
                # A real SQL error: keep the connection (it is still usable in
                # autocommit) and let the caller see the error as-is.
                raise
        if last is not None:  # pragma: no cover — loop always returns or raises
            raise last
        return None


def _template_is_migrated(admin_dsn: str, template: str) -> bool:
    """True when ``template`` carries the migration bookkeeping table.

    Guards against reusing a template left half-built by a crashed/killed run:
    database existence alone is not proof the schema landed.
    """
    import psycopg

    try:
        with psycopg.connect(swap_db(admin_dsn, template)) as con:
            row = con.execute("SELECT to_regclass('public.schema_migrations')").fetchone()
            return bool(row and row[0] is not None)
    except Exception:  # noqa: BLE001 — unreachable/absent template ⇒ treat as not migrated
        return False


def ensure_template(admin_dsn: str, template: str, migrate: Callable[[str], None]) -> None:
    """Create + migrate ``template`` ONCE per process; cross-process race-safe.

    The advisory lock is held across BOTH the create and the migrate so a
    concurrent worker can never clone a partially-migrated template.
    """
    if template in _TEMPLATE_READY:
        return
    with _LOCK:
        if template in _TEMPLATE_READY:
            return
        execute(admin_dsn, "SELECT pg_advisory_lock(%s)", (TEMPLATE_LOCK_ID,))
        try:
            exists = execute(
                admin_dsn,
                "SELECT 1 FROM pg_database WHERE datname=%s",
                (template,),
                fetch="one",
            ) is not None
            if not exists:
                execute(admin_dsn, f'CREATE DATABASE "{template}"')
            # Migrate when freshly created OR when a previous run left it half-built.
            # ``migrate`` is the production idempotent sequence, so re-running is safe.
            if not exists or not _template_is_migrated(admin_dsn, template):
                migrate(swap_db(admin_dsn, template))
        finally:
            execute(admin_dsn, "SELECT pg_advisory_unlock(%s)", (TEMPLATE_LOCK_ID,))
        _TEMPLATE_READY.add(template)


def create_clone(admin_dsn: str, name: str, template: str) -> None:
    """``CREATE DATABASE name TEMPLATE template`` on the shared admin connection."""
    execute(admin_dsn, f'CREATE DATABASE "{name}" TEMPLATE "{template}"')


def drop_clone(admin_dsn: str, name: str) -> None:
    """Drop a throwaway clone, evicting any straggler sessions.

    ``WITH (FORCE)`` makes this immune to a background thread still holding the
    clone open — the race that previously made ``DROP`` fail and leak the database.
    A failure is recorded in :data:`DROP_FAILURES` (reported at session end) rather
    than silently swallowed, and never fails the test that triggered it.
    """
    try:
        execute(admin_dsn, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    except Exception as exc:  # noqa: BLE001 — a leaked throwaway DB must not fail the suite
        DROP_FAILURES.append(f"{name}: {type(exc).__name__}: {exc}")


def sweep(admin_dsn: str, patterns: Iterable[str], keep: Iterable[str] = ()) -> list[str]:
    """Drop leftover harness databases matching SQL LIKE ``patterns``.

    The session-end safety net for clones orphaned by a hard-killed worker (a
    ``SIGKILL``/timeout skips fixture teardown entirely). ``keep`` names are never
    dropped. Returns the names actually dropped.
    """
    keep_set = set(keep)
    dropped: list[str] = []
    for pattern in patterns:
        try:
            rows = execute(
                admin_dsn,
                "SELECT datname FROM pg_database WHERE datname LIKE %s",
                (pattern,),
                fetch="all",
            ) or []
        except Exception:  # noqa: BLE001 — sweeping is best-effort housekeeping
            continue
        for row in rows:
            name = row[0] if not isinstance(row, dict) else row["datname"]
            if name in keep_set:
                continue
            before = len(DROP_FAILURES)
            drop_clone(admin_dsn, name)
            if len(DROP_FAILURES) == before:
                dropped.append(name)
    return dropped


def close(admin_dsn: str | None = None) -> None:
    """Close the shared admin connection(s). Idempotent; never raises."""
    with _LOCK:
        for dsn in ([admin_dsn] if admin_dsn else list(_CONN)):
            _discard(dsn)
