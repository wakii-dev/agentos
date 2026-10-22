"""Throwaway-database guard for the eval-lane CLIs (R-39 / T-22).

``kb_golden_synth._cli_connection`` opens a ``postgresql://`` DSN and then
**writes to it**: it runs the full migrate sequence and seeds a synthetic corpus
(``run_pack`` → ``seed``). Pointed at the live application database that is
destructive — migrations and corpus rows land in the store BU actually serves
from. The CLIs already document the ``--dsn`` as "a THROWAWAY database (it is
written to)", but nothing *enforced* it: a pasted ``$AGENTOS_DB_URL`` would run
straight through.

This module is that enforcement, in ONE place, so both ``kb_golden_synth`` and
``kb_feedback_lane`` (which imports ``_cli_connection`` from the former) are
covered by the same check — the harness's **validation** component (rules §0),
fail-loud rather than silent-wrong.

Design (deterministic, data-driven — no hardcoded host/name, rules §13.1 §4):

* The live target is read from the single config source of truth,
  ``services.api.config.get_db_url()`` (``AGENTOS_DB_URL``). This module never
  touches ``os.environ`` itself (code-health §6); the live DSN is also injectable
  so the guard is testable without the environment.
* A candidate DSN is REFUSED when it resolves to the same
  ``(host, port, dbname)`` as the configured live DSN — that, and not the bare
  name ``agentos`` (the kind port-forward on :5433 and the isolated test
  Postgres on :5434 use it too), is what
  makes a DSN the live store.
* A DSN whose database is the cluster-admin ``postgres`` DB, or that carries no
  database name at all, is refused outright: the lanes migrate + write whatever
  they connect to, and neither of those is ever a correct throwaway target.

Refusal raises :class:`LiveDatabaseRefused`; the message names *why* (which part
matched) without printing credentials — the DSN is reduced to its
``host:port/dbname`` before it ever reaches a string.
"""

from __future__ import annotations

from urllib.parse import urlsplit

__all__ = ["LiveDatabaseRefused", "assert_throwaway_dsn", "safe_target"]

#: Postgres' built-in maintenance database. The eval lanes run DDL + inserts, so
#: connecting them here would mutate the cluster's admin DB — never a throwaway.
_ADMIN_DBNAME = "postgres"


class LiveDatabaseRefused(RuntimeError):
    """Raised when an eval-lane ``--dsn`` points at the live application DB.

    The eval CLIs migrate and seed whatever DSN they are given; running that
    against the live store is destructive, so the guard fails loud here instead
    of letting the connection open.
    """


def _target(dsn: str) -> tuple[str, int | None, str]:
    """``(host, port, dbname)`` of a ``postgresql://`` DSN — the identity used to
    compare two DSNs. Credentials (userinfo) are deliberately dropped: they are
    not part of *which database* a DSN names, and must not reach a log line."""
    parts = urlsplit(dsn)
    host = (parts.hostname or "").lower()
    port = parts.port
    dbname = parts.path.lstrip("/")
    return host, port, dbname


def safe_target(dsn: str) -> str:
    """A credential-free ``host:port/dbname`` rendering of ``dsn``, for messages
    and logs — the password in the userinfo is never emitted."""
    host, port, dbname = _target(dsn)
    where = host or "?"
    if port is not None:
        where = f"{where}:{port}"
    return f"{where}/{dbname or '?'}"


def assert_throwaway_dsn(dsn: str, *, live_dsn: str | None = None) -> str:
    """Refuse ``dsn`` if it is the live application database; return it otherwise.

    ``live_dsn`` defaults to :func:`services.api.config.get_db_url` (the one
    place ``AGENTOS_DB_URL`` is read); pass it explicitly in tests. An empty or
    unset live DSN means there is nothing to match against — the guard cannot
    *prove* the target is live, so it allows it (the migrate step would still
    fail loudly on anything that is not a Postgres it can write).

    Raises :class:`LiveDatabaseRefused` when the candidate names the
    cluster-admin ``postgres`` database, carries no database name, or resolves to
    the same ``(host, port, dbname)`` as the live DSN.
    """
    host, port, dbname = _target(dsn)

    if not dbname:
        raise LiveDatabaseRefused(
            f"refusing eval DSN with no database name ({safe_target(dsn)}): "
            "the lane migrates and seeds whatever it connects to — name an "
            "explicit throwaway database, e.g. $AGENTOPS_TEST_PG_URL")

    if dbname == _ADMIN_DBNAME:
        raise LiveDatabaseRefused(
            f"refusing eval DSN on the admin database {safe_target(dsn)}: the "
            "lane runs DDL + inserts, so it must target a throwaway application "
            "database, never cluster-admin 'postgres'")

    if live_dsn is None:
        from services.api import config
        live_dsn = config.get_db_url("")

    if live_dsn:
        if (host, port, dbname) == _target(live_dsn):
            raise LiveDatabaseRefused(
                f"refusing eval DSN {safe_target(dsn)}: it is the LIVE "
                "application database (matches AGENTOS_DB_URL). The lane "
                "migrates and seeds its target — point --dsn at a throwaway "
                "database (e.g. $AGENTOPS_TEST_PG_URL) instead")

    return dsn
