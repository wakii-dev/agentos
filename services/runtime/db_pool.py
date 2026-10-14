"""Process-global psycopg connection pool with a bulletproof direct-connect fallback.

Data-remediation Phase 2b. Replaces per-call ``psycopg.connect()`` + the
process-wide ``RLock`` in the runtime/registry stores with a lazy, DSN-keyed
``psycopg_pool.ConnectionPool``.

SAFETY-FIRST CONTRACT
=====================
This is a hot-path infra change on a running cluster. The pool must NEVER be able
to break DB access. Therefore:

  * The pool is OPT-IN-by-default but ALWAYS fail-safe. If ``psycopg_pool`` is not
    installed, if pool creation raises, if the pool is disabled by config, or if
    *any* error occurs while acquiring/using a pooled connection, the code
    AUTOMATICALLY falls back to a direct ``psycopg.connect(dsn, row_factory=dict_row)``
    used with the exact same commit-on-clean-exit / rollback-on-error / always-close
    semantics as the legacy code. The fallback path has no dependency on the pool.

  * The pool is POSTGRES-ONLY. ``pooled_connection`` only engages the pool for
    ``postgresql://`` / ``postgres://`` DSNs. For sqlite/test DSNs it would never
    be reached (those go through ``TestStore``), but as defense-in-depth a
    non-postgres DSN routed here still falls back to a direct connect.

COMMIT SEMANTICS
================
The legacy ``with psycopg.connect(...) as con: ...`` and ``PgConnMixin._conn()``
both rely on **commit-on-clean-exit** (psycopg's Connection context manager commits
when the block exits without an exception, rolls back on exception). ``psycopg_pool``
``pool.connection()`` provides the SAME guarantee (verified via psycopg docs: "Transactions
are committed or rolled back upon exiting the connection context"). To be defensive we
also issue an explicit ``conn.commit()`` on clean exit of the pooled path — this is
idempotent (a no-op if the pool's context already committed) and guarantees a write is
never silently lost even if a future psycopg_pool version changed that default.
"""
from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from typing import Any, Iterator

logger = logging.getLogger("agentops.runtime.db_pool")

# application_name tags every backend in pg_stat_activity so AgentOps connections are
# attributable (vs Temporal / Keycloak co-tenants, which otherwise all show an empty
# application_name on the shared instance). It MUST be set on EVERY connect path —
# pooled AND the direct-connect fallback — because during a PG-instability incident the
# fallback is exactly what runs, and that is precisely when attribution matters most.
APPLICATION_NAME = "agentops-runtime"

# DSN-keyed cache of live pools. ``None`` is a sentinel meaning "we tried to build a
# pool for this DSN and failed — don't retry, just fall back" (so a broken pool does
# not re-log / re-raise on every call). Guarded by ``_pools_lock``.
_pools: dict[str, Any] = {}
_pools_lock = threading.Lock()

# Warn at most once that pooling is unavailable, to avoid log spam on the hot path.
_warned_unavailable = False


def _pool_acquire_errors() -> tuple[type[BaseException], ...]:
    """Exception types that mean 'pool acquire failed → fall back to direct connect'.

    Resolved lazily and defensively: if ``psycopg_pool`` / ``psycopg`` cannot be
    imported, we still return a usable tuple so the pool path never breaks on the
    import itself. ``PoolTimeout`` + psycopg connection errors are the acquire-side
    failures; a generic ``Exception`` is intentionally NOT included so a caller's
    domain error is never mistaken for an acquire failure."""
    errs: list[type[BaseException]] = []
    try:
        from psycopg_pool import PoolTimeout, TooManyRequests
        errs.extend([PoolTimeout, TooManyRequests])
    except ImportError:
        pass
    try:
        import psycopg
        errs.extend([psycopg.OperationalError, psycopg.Error])
    except ImportError:
        pass
    return tuple(errs) or (RuntimeError,)


def _is_postgres_dsn(dsn: str) -> bool:
    return bool(dsn) and dsn.startswith(("postgresql://", "postgres://"))


def session_options() -> str:
    """Build the libpq ``options`` string carrying the session safety timeouts.

    THE single place these GUCs are set, so every app connection gets them —
    pooled (``_build_pool`` kwargs) AND the direct-connect fallback
    (``_direct_connection``), which is exactly the path that runs during a PG
    incident. Returns ``""`` when every timeout is disabled, so the caller can
    omit the parameter entirely rather than passing an empty ``-c`` list.

    Only timeouts ``> 0`` are emitted: ``0`` is Postgres' own "disabled" value, and
    emitting ``-c statement_timeout=0`` would *override* a server/role-level default
    an operator may have set deliberately (``ALTER ROLE … SET statement_timeout``).
    Omitting the flag inherits that default instead — strictly more composable.

    NOTE: passed as a connection KEYWORD, so it takes precedence over an
    ``options=`` parameter embedded in the DSN. No DSN in this repo sets one; a
    future DSN that does would need its flags merged here rather than in the URL.

    Imported straight from ``config_flags_extra`` (its owner) rather than through
    the ``services.api.config`` re-export surface: ``config.py`` sits exactly on its
    legacy LOC ceiling, and importing the owning config module directly is the
    established pattern for exactly this reason (see ``get_s3_bucket_if_set``
    callers in ``runtime/perf/*`` and ``api/routes_uploads.py``).
    """
    from services.api.config_flags_extra import (
        get_db_idle_in_txn_timeout_ms,
        get_db_statement_timeout_ms,
    )

    flags: list[str] = []
    idle_ms = get_db_idle_in_txn_timeout_ms()
    if idle_ms > 0:
        flags.append(f"-c idle_in_transaction_session_timeout={idle_ms}")
    stmt_ms = get_db_statement_timeout_ms()
    if stmt_ms > 0:
        flags.append(f"-c statement_timeout={stmt_ms}")
    return " ".join(flags)


def _connect_kwargs(dsn: str = "") -> dict[str, Any]:
    """Connection keywords shared by the pooled and direct-connect paths.

    ``row_factory=dict_row`` (callers index rows by column name) +
    ``application_name`` (pg_stat_activity attribution) + the session timeouts when
    enabled. Built fresh on every call so a ``monkeypatch.setenv`` between tests —
    and an operator's config change on the next pool build — is honoured.

    Behind a transaction pooler (``db_scaling.split_pgbouncer_marker``) we add
    ``prepare_threshold=None`` — the portable PgBouncer fix (T-3); a direct DSN (and the
    no-arg self-test call) keeps psycopg's default, unchanged."""
    from psycopg.rows import dict_row

    kwargs: dict[str, Any] = {
        "row_factory": dict_row,
        "application_name": APPLICATION_NAME,
    }
    opts = session_options()
    if opts:
        kwargs["options"] = opts
    from .db_scaling import split_pgbouncer_marker

    if split_pgbouncer_marker(dsn)[1]:
        kwargs["prepare_threshold"] = None
    return kwargs


def _warn_once(msg: str, *args: Any) -> None:
    global _warned_unavailable
    if not _warned_unavailable:
        _warned_unavailable = True
        logger.warning(msg, *args)


def get_pool(dsn: str) -> Any | None:
    """Return the process-global ``ConnectionPool`` for ``dsn``, creating it lazily.

    One pool per DSN, cached in a module dict guarded by a lock. Returns ``None`` if
    ``psycopg_pool`` is unavailable or pool creation fails (caller then falls back to
    a direct connect). A failed creation is cached as ``None`` so we don't thrash
    trying to rebuild a broken pool on every request.

    Pool config: ``min_size=1`` (keep one warm connection), ``max_size`` from config
    (default 10), ``kwargs={"row_factory": dict_row}`` so pooled connections behave
    identically to the legacy direct connects, ``open=True`` (build the pool eagerly),
    and ``timeout`` from config (acquire wait before the caller falls back).
    """
    if not _is_postgres_dsn(dsn):
        return None

    # Fast path: already cached (pool or the None sentinel).
    cached = _pools.get(dsn, _MISSING)
    if cached is not _MISSING:
        return cached

    with _pools_lock:
        # Re-check under the lock (another thread may have built it).
        cached = _pools.get(dsn, _MISSING)
        if cached is not _MISSING:
            return cached

        pool = _build_pool(dsn)
        _pools[dsn] = pool  # may be None (sentinel) — don't retry a broken DSN
        return pool


# Distinct sentinel so a cached ``None`` (build-failed) is not confused with "absent".
_MISSING = object()


def _reset_role(conn) -> None:
    """Called by psycopg_pool after each connection is returned — ensures no role leaks.
    SET LOCAL ROLE resets on transaction end, but if rollback fails silently, the role
    could persist to the next borrower. This is the authoritative cleanup point."""
    try:
        with conn.cursor() as cur:
            cur.execute("RESET ROLE")
        conn.commit()
    except Exception:
        # Connection may not support roles (e.g., SQLite in tests) or may be broken.
        # Swallow the error — the pool's own liveness check will discard a broken connection.
        pass


def _build_pool(dsn: str) -> Any | None:
    """Construct a single ConnectionPool for ``dsn`` or return None on any failure."""
    try:
        from psycopg_pool import ConnectionPool
    except ImportError as exc:
        _warn_once(
            "psycopg_pool not installed — connection pooling disabled, falling back "
            "to direct psycopg.connect() for all DB I/O (%s)", exc,
        )
        return None

    from services.api.config import get_db_pool_max_size, get_db_pool_timeout_s

    max_size = max(1, get_db_pool_max_size())
    timeout = get_db_pool_timeout_s()
    # Strip any ``?pgbouncer=true`` marker before libpq sees it (db_scaling, T-3).
    from .db_scaling import split_pgbouncer_marker

    clean_dsn = split_pgbouncer_marker(dsn)[0]
    pool = None
    try:
        pool = ConnectionPool(
            conninfo=clean_dsn,
            min_size=1,
            max_size=max_size,
            # application_name (module constant) tags every backend in pg_stat_activity
            # so AgentOps connections are attributable — see APPLICATION_NAME. The same
            # dict also carries the session safety timeouts (see ``session_options``) so
            # a pooled connection can never sit idle-in-transaction forever, and
            # prepare_threshold=None when ``dsn`` targets PgBouncer (T-3).
            kwargs=_connect_kwargs(dsn),
            open=True,
            timeout=timeout,
            name=APPLICATION_NAME,
            # The pool does NOT monitor connection health on its own: without a
            # check it can hand out a connection the server already closed (idle
            # timeout, network blip, Postgres restart), and the caller's first
            # query would then raise where a fresh connect would have succeeded.
            # `check_connection` runs a cheap liveness probe at acquire time and
            # transparently discards+replaces a dead connection — essential for a
            # long-running cluster so the pool can never silently degrade DB access.
            check=ConnectionPool.check_connection,
            # Reset session state (especially role) after each connection is returned.
            # db_insert uses SET LOCAL ROLE domain_writer for the INSERT — SET LOCAL
            # resets on transaction end, but this callback ensures clean state regardless.
            reset=_reset_role,
        )
        # Block briefly for the warm connection so a fundamentally broken DSN
        # (bad host/creds) fails HERE and is cached as None → callers fall back,
        # rather than every request paying the acquire timeout.
        pool.wait(timeout=timeout)
        logger.info(
            "DB connection pool ready (dsn-host=%s, min=1, max=%s, timeout=%ss)",
            _dsn_host(clean_dsn), max_size, timeout,
        )
        return pool
    except Exception as exc:  # pool build/warmup failed — never let it break DB access
        _warn_once(
            "DB connection pool init failed — falling back to direct "
            "psycopg.connect() for all DB I/O (%s)", exc,
        )
        # Best-effort: close a half-open pool so we don't leak its worker threads.
        if pool is not None:
            try:
                pool.close()
            except Exception:
                pass
        return None


def _dsn_host(dsn: str) -> str:
    """Extract just host[:port]/db from a DSN for logging (never log credentials)."""
    try:
        after_at = dsn.split("@", 1)[1] if "@" in dsn else dsn.split("://", 1)[1]
        return after_at
    except (IndexError, AttributeError):
        return "?"


@contextmanager
def _direct_connection(dsn: str) -> Iterator[Any]:
    """The legacy direct-connect path — the bulletproof fallback.

    Byte-for-byte the semantics of ``with psycopg.connect(dsn, row_factory=dict_row)``
    that the runtime + registry stores relied on: commit on clean exit, rollback on
    exception, always close. No dependency on the pool whatsoever."""
    import psycopg

    # Set application_name on the fallback too (psycopg passes unknown kwargs to libpq):
    # this direct path is exactly what runs during a PG-instability incident, so its
    # backends must stay attributable. ``_connect_kwargs`` also carries the session
    # timeouts + prepare_threshold=None behind PgBouncer (T-3; marker stripped first).
    from .db_scaling import split_pgbouncer_marker

    clean_dsn = split_pgbouncer_marker(dsn)[0]
    con = psycopg.connect(clean_dsn, **_connect_kwargs(dsn))
    try:
        yield con
        con.commit()
    except BaseException:
        try:
            con.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            con.close()
        except Exception:
            pass


def _safe_cm_exit(cm: Any, exc: BaseException) -> None:
    """Drive ``cm.__exit__`` for an error path (pool CM rolls back + returns the conn)
    WITHOUT letting a failing teardown mask the original ``exc``.

    The caller re-raises ``exc`` after this returns. If the pool's ``__exit__`` itself
    raises (e.g. rollback on an already-broken connection), we swallow that secondary
    error — exactly as the legacy direct path guards ``con.rollback()`` with
    ``except Exception: pass`` — so the genuine caller/commit error is what propagates."""
    try:
        cm.__exit__(type(exc), exc, exc.__traceback__)
    except Exception:  # secondary teardown error must not shadow the real one
        pass


@contextmanager
def pooled_connection(dsn: str) -> Iterator[Any]:
    """Yield a DB connection — from the pool when possible, else a direct connect.

    Drop-in replacement for ``with psycopg.connect(dsn, row_factory=dict_row) as c``.
    Commit-on-clean-exit / rollback-on-exception / always-return semantics are
    preserved EXACTLY on both paths.

    Path selection (fail-safe at every step):
      1. Pooling disabled by config, or non-postgres DSN → direct connect.
      2. ``get_pool(dsn)`` returns None (pool unavailable) → direct connect.
      3. Otherwise acquire from the pool. If acquisition itself raises (e.g. the
         pool is closed, or the acquire times out) → direct connect.

    Once a connection is yielded (pooled or direct), an exception raised by the
    *caller's* body is NOT swallowed — it propagates after the connection rolls back,
    identical to today. We only fall back on errors from the pool machinery itself,
    never on caller errors.
    """
    from services.api.config import get_db_pool_enabled

    use_pool = False
    pool = None
    if get_db_pool_enabled() and _is_postgres_dsn(dsn):
        try:
            pool = get_pool(dsn)
            use_pool = pool is not None
        except Exception as exc:  # get_pool is already defensive, but never trust it
            logger.warning("get_pool raised unexpectedly; using direct connect (%s)", exc)
            use_pool = False

    if not use_pool:
        with _direct_connection(dsn) as con:
            yield con
        return

    # Acquire from the pool. Errors from the ACQUIRE (PoolTimeout, pool closed, etc.)
    # → fall back to direct connect. Errors from the caller body must propagate.
    try:
        cm = pool.connection()  # context manager that commits/rollbacks on exit
        con = cm.__enter__()
    except _pool_acquire_errors() as exc:
        logger.warning(
            "pool acquire failed (%s); falling back to direct psycopg.connect()", exc,
        )
        _note_acquire_timeout()  # pool-exhaustion signal (TD-0315)
        with _direct_connection(dsn) as con:
            yield con
        return

    # We hold a pooled connection. From here, mirror the legacy CM exactly:
    # yield → on clean exit commit and return the conn to the pool → on caller
    # error let the pool CM roll back and return the conn → re-raise the caller's
    # error (never swallow it).
    try:
        yield con
    except BaseException as exc:
        # Hand the caller's error to the pool CM (rolls back, returns the conn),
        # then re-raise the ORIGINAL caller error. _safe_cm_exit ensures a failing
        # teardown never masks that original error.
        _safe_cm_exit(cm, exc)
        raise
    else:
        # Explicit commit so a write is never silently lost (belt-and-suspenders;
        # the pool CM's own clean-exit __exit__ would commit again, a harmless
        # no-op on an already-committed/empty transaction). CRITICAL: a commit
        # FAILURE means the write did NOT persist — it must NOT be swallowed (that
        # would be silent data loss). Mirror the legacy direct path exactly: roll
        # back and propagate the commit error to the caller.
        try:
            con.commit()
        except BaseException as exc:
            _safe_cm_exit(cm, exc)
            raise
        # Clean exit: return the conn to the pool. If this teardown itself raises
        # (rare — e.g. the reset query fails), surface it; there is no caller error
        # to preserve here and the transaction is already committed.
        cm.__exit__(None, None, None)


# ── Pool observability (TD-0315) ─────────────────────────────────────────────
# Prometheus signals for the connection pool: a counter for acquire timeouts (the
# pool-exhaustion signal that forced a direct-connect fallback) + live gauges
# (size / available / in-use / waiting) read from ``psycopg_pool.get_stats()`` at
# SCRAPE time, so the numbers can never drift from the pool's own view. FAIL-SAFE:
# if prometheus_client is unavailable the metrics degrade to no-ops — observability
# must NEVER break DB access (this module's prime directive). Registered on the
# default REGISTRY, which the api's ``/metrics`` endpoint exposes.
try:
    from prometheus_client import Counter as _Counter
    from prometheus_client.core import REGISTRY as _PROM_REGISTRY
    from prometheus_client.core import GaugeMetricFamily as _GaugeFamily

    _POOL_ACQUIRE_TIMEOUT = _Counter(
        "agentops_db_pool_acquire_timeout_total",
        "Pooled-connection acquires that timed out/failed and fell back to a direct "
        "psycopg.connect() — the pool-exhaustion signal (TD-0315)",
    )

    class _PoolStatsCollector:
        """Yield live pool gauges from ``psycopg_pool.get_stats()`` at scrape time.
        One ``pool`` label = host[:port]/db from :func:`_dsn_host` (never creds)."""

        def collect(self):  # noqa: D401 - prometheus collector protocol
            size = _GaugeFamily("agentops_db_pool_size",
                                "Connections currently in the pool", labels=["pool"])
            avail = _GaugeFamily("agentops_db_pool_available",
                                 "Idle connections available to acquire now", labels=["pool"])
            in_use = _GaugeFamily("agentops_db_pool_in_use",
                                  "Connections checked out (size - available)", labels=["pool"])
            waiting = _GaugeFamily("agentops_db_pool_requests_waiting",
                                   "Callers blocked waiting for a connection", labels=["pool"])
            with _pools_lock:
                items = [(d, p) for d, p in _pools.items() if p is not None]
            for dsn, pool in items:
                try:
                    stats = pool.get_stats()
                except Exception:  # noqa: BLE001 - a stats fault must not break /metrics
                    continue
                host = _dsn_host(dsn)
                s = float(stats.get("pool_size", 0) or 0)
                a = float(stats.get("pool_available", 0) or 0)
                size.add_metric([host], s)
                avail.add_metric([host], a)
                in_use.add_metric([host], max(s - a, 0.0))
                waiting.add_metric([host], float(stats.get("requests_waiting", 0) or 0))
            yield size
            yield avail
            yield in_use
            yield waiting

    try:
        _PROM_REGISTRY.register(_PoolStatsCollector())
    except Exception:  # noqa: BLE001 - double-register/registry issue → skip the gauges
        logger.debug("db_pool: pool-stats collector not registered", exc_info=True)
except Exception:  # noqa: BLE001 - prometheus_client unavailable → metrics are no-ops
    _POOL_ACQUIRE_TIMEOUT = None  # type: ignore[assignment]


def _note_acquire_timeout() -> None:
    """Increment the acquire-timeout counter (no-op if metrics are unavailable)."""
    if _POOL_ACQUIRE_TIMEOUT is not None:
        try:
            _POOL_ACQUIRE_TIMEOUT.inc()
        except Exception:  # noqa: BLE001 - a metric must never break the fallback path
            pass


def close_all_pools() -> None:
    """Best-effort: close every live pool (FastAPI shutdown / test teardown).

    Idempotent and never raises — the OS reclaims sockets on process exit anyway, so
    this is purely to release pool worker threads cleanly. Cached ``None`` sentinels
    are skipped."""
    with _pools_lock:
        items = list(_pools.items())
        _pools.clear()
    for dsn, pool in items:
        if pool is None:
            continue
        try:
            pool.close()
            logger.info("Closed DB connection pool (dsn-host=%s)", _dsn_host(dsn))
        except Exception as exc:
            logger.warning("Error closing DB pool (dsn-host=%s): %s", _dsn_host(dsn), exc)
