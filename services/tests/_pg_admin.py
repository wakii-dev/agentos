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

import hashlib
import os
import re
import threading
import time
from pathlib import Path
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


# TD-0558 — throwaway clone names embed the creating process's start epoch, so ANY
# session can tell a clone orphaned by a crashed/killed run from a live one. 6h is far
# longer than any suite run here (a full ``-n 4`` run is ~25 min) and other sessions run
# pytest concurrently against the same server, so only clones that old are swept.
STALE_CLONE_MAX_AGE_S = 6 * 3600
STALE_CLONE_PREFIXES = ("agentos_t_", "agentos_flip_")
_PROCESS_EPOCH = int(time.time())
# ``<prefix><worker>_<run>_<epoch10>_<hex10>``: epoch + hex are anchored at the end, so a
# legacy name (``<worker>_<run8>_<hex10>``) and the per-worker default DB never match.
_CLONE_EPOCH_RE = re.compile(r"_(\d{10})_[0-9a-f]{10}$")


def worker_tag() -> str:
    """This process's xdist worker id + pytest run id + start epoch, for clone names.

    The run id matters: every concurrent pytest session has workers named ``gw0``/``gw1``,
    so a worker-only tag let one session's end-of-run sweep DROP another live session's
    clones. xdist shares ``PYTEST_XDIST_TESTRUNUID`` across one session's workers;
    without xdist the pid is it. The epoch lets :func:`sweep_stale` age-gate (TD-0558).
    """
    worker = os.environ.get("PYTEST_XDIST_WORKER", "master").replace("-", "_").lower()
    run = (os.environ.get("PYTEST_XDIST_TESTRUNUID") or f"p{os.getpid()}")[:8].lower()
    return f"{worker}_{run}_{_PROCESS_EPOCH}"


def clone_epoch(name: str) -> int | None:
    """Creation epoch embedded in a throwaway clone name, or ``None`` (legacy/kept DB)."""
    m = _CLONE_EPOCH_RE.search(name)
    return int(m.group(1)) if m else None


def sweep_stale(
    admin_dsn: str, *, max_age_s: int = STALE_CLONE_MAX_AGE_S, now: float | None = None,
    prefixes: Iterable[str] = STALE_CLONE_PREFIXES,
) -> list[str]:
    """Drop ANY session's throwaway clones whose embedded epoch is older than ``max_age_s``.

    :func:`sweep` only removes this run's own names, so a run that was SIGKILLed before
    ``pytest_sessionfinish`` leaked its clones forever (TD-0558). Names without an epoch
    are never touched (unknown age ⇒ keep), nor is anything younger than the cut-off.
    """
    cutoff = (time.time() if now is None else now) - max_age_s
    stale: list[str] = []
    for prefix in prefixes:
        like = prefix.replace("_", "\\_") + "%"
        try:
            rows = execute(admin_dsn, "SELECT datname FROM pg_database WHERE datname LIKE %s",
                           (like,), fetch="all") or []
        except Exception:  # noqa: BLE001 — sweeping is best-effort housekeeping
            continue
        for row in rows:
            name = row[0] if not isinstance(row, dict) else row["datname"]
            epoch = clone_epoch(name)
            if epoch is not None and epoch < cutoff:
                stale.append(name)
    dropped: list[str] = []
    for name in stale:
        before = len(DROP_FAILURES)
        drop_clone(admin_dsn, name)
        if len(DROP_FAILURES) == before:
            dropped.append(name)
    return dropped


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


def migration_fingerprint(root: Path) -> str:
    """sha256 over the migration SOURCES (``services/runtime/migrat*`` + ``migrate.py``).

    The template DB outlives the process that migrated it (its name is fixed), so
    "``schema_migrations`` exists" only proves the template was migrated by SOME
    earlier code — not by this tree. A migration added since then (e.g. a new table)
    is then missing from every clone and surfaces as ``relation "…" does not exist``
    in tests that never touched the migration. The fingerprint ties the template to
    the migration code that built it.

    Also hashes the ``*schema_ddl.py`` modules: some migrations deliberately import
    their DDL TEXT from the owning package (``tools/mcp_schema_ddl.py``,
    ``intent/schema_ddl.py``) so tests and migration run one copy — an edit there is a
    migration change too, and missing it reused a stale template.
    """
    runtime = root / "services" / "runtime"
    files = sorted(
        [*runtime.glob("migrations/**/*.py"), *runtime.glob("migrations_*.py"),
         *runtime.glob("**/*schema_ddl.py"), runtime / "migrate.py"],
        key=lambda f: f.as_posix(),
    )
    digest = hashlib.sha256()
    for f in files:
        if f.is_file():
            digest.update(f.relative_to(root).as_posix().encode())
            digest.update(f.read_bytes())
    return "mig:" + digest.hexdigest()[:32]


# TD-1013/1407/1421/1427 — the template and per-worker DBs are NAMED by the migration
# fingerprint, so two worktrees with different migration code never share (and never
# re-migrate) one database. Migrations are additive: re-migrating a shared template
# under another tree's code kept that tree's DROP DEFAULT / CHECK constraints alive.
FLIP_TEMPLATE_PREFIX = "agentos_flip_tmpl_"
# Exact shapes this harness creates; the stale sweep drops NOTHING else. Per-test clones
# (``agentos_flip_<worker>_<run>_<epoch>_<hex>``) and legacy names never match.
_HARNESS_DB_RE = re.compile(
    r"^agentos_flip_(?:tmpl_(?P<tmpl>[0-9a-f]{8})|(?P<fp>[0-9a-f]{8})_(?:master|gw[0-9]+))$")
# Another fingerprint's template/worker DBs are swept only when unused for this long.
# 72h: well past any suite run (~25 min) and a weekend of an idle worktree; a tree whose
# DBs were swept simply rebuilds them on its next run. Unstamped ⇒ age unknown ⇒ kept.
STALE_TEMPLATE_MAX_AGE_S = 72 * 3600
_USED_SEP = " used="


def fingerprint_tag(fingerprint: str) -> str:
    """The 8-hex name tag of a ``mig:<hex>`` fingerprint; raises on any other shape."""
    tag = fingerprint.rpartition(":")[2][:8]
    if not re.fullmatch(r"[0-9a-f]{8}", tag):
        raise ValueError(f"not a migration fingerprint: {fingerprint!r}")
    return tag


def template_name(fingerprint: str) -> str:
    """``agentos_flip_tmpl_<fp8>`` — one template per migration fingerprint."""
    return FLIP_TEMPLATE_PREFIX + fingerprint_tag(fingerprint)


def worker_db_name(fingerprint: str, worker: str) -> str:
    """``agentos_flip_<fp8>_<worker>`` — the per-xdist-worker default DB."""
    return f"agentos_flip_{fingerprint_tag(fingerprint)}_{worker.replace('-', '_').lower()}"


def _parse_stamp(comment: str | None) -> tuple[str | None, int | None]:
    """``COMMENT ON DATABASE`` → ``(fingerprint, last_used_epoch)``; legacy = no epoch."""
    if not comment:
        return None, None
    fp, sep, used = comment.partition(_USED_SEP)
    return fp, (int(used) if sep and used.isdigit() else None)


def database_fingerprint(admin_dsn: str, db: str) -> str | None:
    """The fingerprint recorded on ``db`` (``COMMENT ON DATABASE``), or ``None``."""
    row = execute(
        admin_dsn,
        "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname=%s",
        (db,), fetch="one",
    )
    return _parse_stamp(row[0] if row else None)[0]


def set_database_fingerprint(
    admin_dsn: str, db: str, fingerprint: str, *, now: float | None = None,
) -> None:
    """Stamp ``db`` with ``fingerprint`` + last-used epoch (the stale sweep's age).
    Utility statements take no bind params, so both parts are composed as quoted SQL."""
    from psycopg import sql

    used = int(time.time() if now is None else now)
    execute(admin_dsn, sql.SQL("COMMENT ON DATABASE {} IS {}").format(
        sql.Identifier(db), sql.Literal(f"{fingerprint}{_USED_SEP}{used}")))


def _rebuild(admin_dsn: str, db: str, build: Callable[[], None]) -> None:
    """Drop ``db`` if present and build it FRESH — never migrate on top of foreign state."""
    execute(admin_dsn, f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
    build()


def ensure_template(
    admin_dsn: str, template: str, migrate: Callable[[str], None],
    *, fingerprint: str | None = None,
) -> None:
    """Create + migrate ``template`` ONCE per process; cross-process race-safe.

    The advisory lock is held across create, migrate AND stamp, so a concurrent worker
    can never clone a partially-migrated template. An existing template is REUSED only
    when it carries exactly ``fingerprint`` (stamped after a complete migration, so a
    half-built one never has it); anything else — a foreign/legacy stamp, no stamp — is
    dropped and built fresh. It is never re-migrated in place: migrations are additive,
    so a foreign tree's constraints would survive (TD-1407). Without ``fingerprint`` the
    ``schema_migrations`` probe is the validity check.
    """
    if template in _TEMPLATE_READY:
        return
    with _LOCK:
        if template in _TEMPLATE_READY:
            return
        execute(admin_dsn, "SELECT pg_advisory_lock(%s)", (TEMPLATE_LOCK_ID,))
        try:
            exists = execute(admin_dsn, "SELECT 1 FROM pg_database WHERE datname=%s",
                             (template,), fetch="one") is not None
            valid = exists and (
                database_fingerprint(admin_dsn, template) == fingerprint
                if fingerprint is not None else _template_is_migrated(admin_dsn, template))
            if not valid:
                def build() -> None:
                    execute(admin_dsn, f'CREATE DATABASE "{template}"')
                    migrate(swap_db(admin_dsn, template))
                if exists:
                    _rebuild(admin_dsn, template, build)
                else:
                    build()
            if fingerprint is not None:
                set_database_fingerprint(admin_dsn, template, fingerprint)
        finally:
            execute(admin_dsn, "SELECT pg_advisory_unlock(%s)", (TEMPLATE_LOCK_ID,))
        _TEMPLATE_READY.add(template)


def ensure_worker_db(admin_dsn: str, db: str, template: str, fingerprint: str) -> None:
    """Ensure the per-worker default DB is a clone of ``template`` built by ``fingerprint``.

    Under the template advisory lock so it cannot race :func:`sweep_stale_harness_dbs`
    (or a sibling worker); re-stamps the last-used epoch on every process start.
    """
    with _LOCK:
        execute(admin_dsn, "SELECT pg_advisory_lock(%s)", (TEMPLATE_LOCK_ID,))
        try:
            exists = execute(admin_dsn, "SELECT 1 FROM pg_database WHERE datname=%s",
                             (db,), fetch="one") is not None
            if not (exists and database_fingerprint(admin_dsn, db) == fingerprint):
                _rebuild(admin_dsn, db, lambda: create_clone(admin_dsn, db, template))
            set_database_fingerprint(admin_dsn, db, fingerprint)
        finally:
            execute(admin_dsn, "SELECT pg_advisory_unlock(%s)", (TEMPLATE_LOCK_ID,))


def stale_harness_dbs(
    rows: Iterable[tuple[str, str | None]], *, own_fingerprint: str, now: float,
    max_age_s: int = STALE_TEMPLATE_MAX_AGE_S,
) -> list[str]:
    """Pure selector over ``(datname, comment)``: exact harness names of ANOTHER
    fingerprint whose last-used stamp is older than ``max_age_s``. No stamp ⇒ kept."""
    own = fingerprint_tag(own_fingerprint)
    cutoff = now - max_age_s
    out: list[str] = []
    for name, comment in rows:
        m = _HARNESS_DB_RE.fullmatch(name)
        if not m or (m.group("tmpl") or m.group("fp")) == own:
            continue
        used = _parse_stamp(comment)[1]
        if used is not None and used < cutoff:
            out.append(name)
    return out


def sweep_stale_harness_dbs(
    admin_dsn: str, *, own_fingerprint: str, now: float | None = None,
    max_age_s: int = STALE_TEMPLATE_MAX_AGE_S,
) -> list[str]:
    """Drop other fingerprints' templates + per-worker DBs unused for ``max_age_s``.

    Takes the template advisory lock with ``pg_try_advisory_lock`` (a session busy
    migrating is never waited on — the sweep just skips this time), and re-reads the
    stamps under it, so a tree that stamps "used" first is never swept from under itself.
    """
    if not execute(admin_dsn, "SELECT pg_try_advisory_lock(%s)", (TEMPLATE_LOCK_ID,),
                   fetch="one")[0]:
        return []
    try:
        rows = execute(
            admin_dsn,
            "SELECT datname, shobj_description(oid, 'pg_database') FROM pg_database "
            "WHERE datname LIKE %s", ("agentos\\_flip\\_%",), fetch="all") or []
        names = stale_harness_dbs([(r[0], r[1]) for r in rows], own_fingerprint=own_fingerprint,
                                  now=time.time() if now is None else now, max_age_s=max_age_s)
        dropped: list[str] = []
        for name in names:
            before = len(DROP_FAILURES)
            drop_clone(admin_dsn, name)
            if len(DROP_FAILURES) == before:
                dropped.append(name)
        return dropped
    finally:
        execute(admin_dsn, "SELECT pg_advisory_unlock(%s)", (TEMPLATE_LOCK_ID,))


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
