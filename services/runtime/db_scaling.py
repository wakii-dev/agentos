"""Scaled-topology DB connection handling (R-9 PgBouncer · R-10 read replica).

Companion to :mod:`services.runtime.db_pool` (the core pool + bulletproof
direct-connect fallback). Kept separate so ``db_pool`` stays within its size budget
and so the two deployment-topology concerns introduced by the enterprise-scale work
live in one cohesive place:

* **R-9 — PgBouncer / transaction pooler.** :func:`split_pgbouncer_marker` detects
  (from the DSN only — this is not a config module, so no ``os.environ`` read) when a
  connection targets a transaction-pooling middleware, so :mod:`db_pool` can disable
  psycopg server-side prepared statements (``prepare_threshold=None``) — the portable
  fix for "prepared statement does not exist" under ``pool_mode=transaction``.

* **R-10 — read replica.** :func:`read_connection` routes read-only work (KB
  retrieval, audit reads) to ``settings.db_read_url`` when configured, else the
  primary, through the same fail-safe ``db_pool`` machinery; it degrades to the
  primary (loud + metric) when a configured replica is unreachable at connect time.

Everything here reuses ``db_pool``'s pool/fallback so there is exactly ONE connect
path. Imports from ``db_pool`` are function-level (lazy) so the two modules can refer
to each other without an import-time cycle (``db_pool`` lazily imports
:func:`split_pgbouncer_marker` from here on its connect path).
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Iterator

logger = logging.getLogger("agentops.runtime.db_scaling")


# ── R-9: PgBouncer / transaction-pooler DSN marker ───────────────────────────
# Behind a transaction-pooling middleware (PgBouncer pool_mode=transaction, AWS RDS
# Proxy, FPT Cloud pooler) a client connection is remapped to a DIFFERENT server
# connection per transaction, so a psycopg3 server-side PREPARE issued on one server
# connection is absent on the next → "prepared statement ... does not exist". psycopg's
# own guidance (docs/advanced/prepare.html) is to DISABLE prepared statements via
# ``prepare_threshold=None``; that is portable to EVERY pooler version. Passthrough would
# otherwise need PgBouncer >= 1.22 AND ``max_prepared_statements>0`` AND libpq from
# PostgreSQL 17 on the client — none guaranteed on the runtime image — so None is the
# safe, portable choice. A DIRECT Postgres DSN keeps psycopg's default (5), so the test
# suite + any direct-connect deploy are byte-for-byte unchanged.
#
# Detection is DSN-only: an explicit ``?pgbouncer=true`` query marker (portable to a
# pooler whose hostname does not contain "pgbouncer", e.g. an RDS-Proxy endpoint) OR a
# host literally containing "pgbouncer" (the local service name). The marker is STRIPPED
# before the DSN reaches psycopg (libpq rejects unknown keywords).
_PGBOUNCER_QUERY_KEYS = ("pgbouncer", "transaction_pooling")
_PGBOUNCER_TRUE = ("1", "true", "yes", "on", "")


def _is_postgres_dsn(dsn: str) -> bool:
    """Inlined (not imported from db_pool) so this stays dependency-free at module
    load — the same postgres-scheme test db_pool uses."""
    return bool(dsn) and dsn.startswith(("postgresql://", "postgres://"))


def split_pgbouncer_marker(dsn: str) -> tuple[str, bool]:
    """Return ``(clean_dsn, behind_pooler)``.

    ``clean_dsn`` is ``dsn`` with any recognised PgBouncer query marker removed
    (byte-identical to ``dsn`` when there is none). ``behind_pooler`` is True when the
    DSN carries that marker or its host contains "pgbouncer". Never raises on a
    malformed DSN — it degrades to a substring check and returns the dsn untouched.
    """
    if not _is_postgres_dsn(dsn):
        return dsn, False
    try:
        from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

        parts = urlsplit(dsn)
        marked = False
        kept: list[tuple[str, str]] = []
        for key, val in parse_qsl(parts.query, keep_blank_values=True):
            if key.lower() in _PGBOUNCER_QUERY_KEYS:
                marked = marked or (val.lower() in _PGBOUNCER_TRUE)
                continue  # drop the marker either way (libpq would reject it)
            kept.append((key, val))
        behind = marked or ("pgbouncer" in (parts.hostname or "").lower())
        clean = urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(kept), parts.fragment)
        )
        return clean, behind
    except Exception:  # noqa: BLE001 - never corrupt a DSN on a parse edge case
        return dsn, ("pgbouncer" in dsn.lower())


# ── R-10: read-replica routing ───────────────────────────────────────────────
# ``agentops_db_read_replica_degrade_total`` counts read acquires that could not
# reach the configured replica and degraded to the primary (restart / failover
# window). FAIL-SAFE: no-op when prometheus_client is unavailable — observability
# must never break DB access. Registered on the default REGISTRY (api /metrics).
try:
    from prometheus_client import Counter as _Counter

    _READ_REPLICA_DEGRADE = _Counter(
        "agentops_db_read_replica_degrade_total",
        "Read-only acquires that could not reach the configured read replica and "
        "degraded to the primary (R-10 — replica restart / failover window)",
    )
except Exception:  # noqa: BLE001 - prometheus_client unavailable → metric is a no-op
    _READ_REPLICA_DEGRADE = None  # type: ignore[assignment]


def _note_read_replica_degrade() -> None:
    """Increment the read-replica-degrade counter (no-op if metrics unavailable)."""
    if _READ_REPLICA_DEGRADE is not None:
        try:
            _READ_REPLICA_DEGRADE.inc()
        except Exception:  # noqa: BLE001 - a metric must never break the read path
            pass


def resolve_read_dsn() -> str:
    """The read-replica DSN (``settings.db_read_url``) or ``""`` when none is set.

    Read from the frozen ``settings`` attribute, NOT ``os.environ`` — this module is
    not a config module (code-health guardrail). At deploy the env is injected before
    the process imports config, so the frozen value reflects ``AGENTOPS_DB_READ_URL``;
    tests patch this helper (or the attribute) directly. ``""`` ⇒ caller uses primary.
    """
    try:
        from services.api.config import settings

        return str(getattr(settings, "db_read_url", "") or "").strip()
    except Exception:  # noqa: BLE001 - settings import must never break DB access
        return ""


@contextmanager
def read_connection() -> Iterator[Any]:
    """Yield a connection for READ-ONLY paths (retrieval, audit reads) — R-10.

    Targets the read replica (``settings.db_read_url``) when configured, else the
    primary (``get_db_url()``). Goes through ``db_pool.pooled_connection`` (pool →
    direct-connect fallback, commit-on-exit), so a read-only body's clean-exit commit
    is a harmless no-op. Callers MUST NOT write through this handle — a hot-standby
    replica rejects writes loudly (correct fail-loud, never silent).

    When a DISTINCT replica is configured but cannot be reached at connect time, the
    read degrades to the primary (warn + ``agentops_db_read_replica_degrade_total``)
    so a replica restart / failover window never takes retrieval down."""
    from services.api.config import get_db_url

    from .db_pool import _dsn_host, _safe_cm_exit, pooled_connection

    read_dsn = resolve_read_dsn()
    primary_dsn = get_db_url()
    if not read_dsn:
        read_dsn = primary_dsn

    # No distinct replica → straight through the primary pool (today's behaviour).
    if not read_dsn or read_dsn == primary_dsn or not _is_postgres_dsn(read_dsn):
        with pooled_connection(read_dsn) as con:
            yield con
        return

    # Distinct replica configured: open it; on a CONNECT-time failure degrade to the
    # primary. ``pooled_connection.__enter__`` runs up to its yield (pool build /
    # acquire or direct connect), so an unreachable replica raises HERE, before the
    # caller's body — exactly the window where degrading to the primary is safe.
    try:
        cm = pooled_connection(read_dsn)
        con = cm.__enter__()
    except Exception as exc:  # noqa: BLE001 - replica unreachable → degrade to primary
        logger.warning(
            "read replica unavailable; degrading reads to primary (dsn-host=%s): %s",
            _dsn_host(split_pgbouncer_marker(read_dsn)[0]), exc,
        )
        _note_read_replica_degrade()
        with pooled_connection(primary_dsn) as con:
            yield con
        return

    try:
        yield con
    except BaseException as exc:
        _safe_cm_exit(cm, exc)
        raise
    else:
        cm.__exit__(None, None, None)


__all__ = ["read_connection", "resolve_read_dsn", "split_pgbouncer_marker"]
