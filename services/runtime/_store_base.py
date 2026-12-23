"""Shared primitives for the dual-backend SoT stores (config→SoT cleanup, D1).

Before this module ~12 stores hand-rolled an identical scaffold: a UTC
``_now_iso()``, a ``_is_postgres_url()`` DSN check, a ``_PgStore._conn()`` that
opens a psycopg connection with ``dict_row``, and a ``_get_store()`` singleton
that picks the Postgres backend vs an in-memory fallback by reading
``config.get_db_url()``. This module owns those shared primitives so each store
keeps ONLY its table-specific logic (SQL, seed, columns, sot_cache namespaces,
invalidate-on-write).

Contract preserved exactly:
  * ``now_iso()`` — ``datetime.now(timezone.utc).isoformat()`` (UTC ISO-8601).
  * ``is_postgres_dsn(url)`` — True for ``postgresql://`` / ``postgres://`` URLs.
  * ``PgConnMixin`` — ``__init__(dsn)`` stores ``self._dsn``; ``_conn()`` returns a
    new ``psycopg.connect(dsn, row_factory=dict_row)`` connection. ``_conn`` stays
    an instance method so tests can monkeypatch it on an instance (the marketplace
    persistence test does exactly this).
  * ``select_backend(pg_factory, mem_factory)`` — reads ``config.get_db_url()``
    LAZILY on every call (so monkeypatching ``AGENTOS_DB_URL`` between tests is
    honoured) and returns ``pg_factory(dsn)`` for a Postgres URL, else
    ``mem_factory()``. Each store keeps its own module-level ``_store`` global and
    a thin ``_get_store()`` that calls this — so ``_get_store`` and ``_store``
    remain monkeypatch targets per store (tests rely on that).
"""
from __future__ import annotations

import re
from contextlib import contextmanager
from typing import Any, Callable, Iterator, TypeVar

from services.time_utils import utc_now_iso as now_iso  # noqa: F401 — compatibility surface


def is_postgres_dsn(url: str) -> bool:
    """True when ``url`` is a Postgres DSN (``postgresql://`` / ``postgres://``)."""
    return bool(url) and url.startswith(("postgresql://", "postgres://"))


class PgConnMixin:
    """Mixin for the Postgres backend of a dual-backend store.

    Provides the identical ``__init__(dsn)`` + ``_conn()`` the stores copy-pasted.
    ``_conn()`` yields a connection (``row_factory=dict_row``) for the duration of a
    ``with self._conn() as c:`` block — committing on clean exit, rolling back on
    error, always returning/closing the connection. Subclasses add only their
    table-specific methods (and may still define extra ``__init__`` work by overriding
    and calling ``super().__init__(dsn)``).

    Phase-2b: ``_conn()`` now delegates to ``db_pool.pooled_connection`` — a pooled
    connection when the pool is available, else an automatic fallback to a direct
    ``psycopg.connect()`` (byte-for-byte the legacy behavior). Commit-on-exit is
    preserved, so the existing ``with self._conn() as c: ... c.commit()`` call sites
    (which commit explicitly) keep working unchanged, and any read-only caller that
    relied on the implicit commit is also unaffected. ``_conn`` stays an instance
    method so tests can still monkeypatch it on an instance."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    @contextmanager
    def _conn(self) -> Iterator[Any]:
        from .db_pool import pooled_connection

        with pooled_connection(self._dsn) as con:
            yield con


def _with_tiebreak(order_by: str, tiebreak: str) -> str:
    """Append the unique-key ``tiebreak`` to ``order_by`` (fail-loud when it is empty)."""
    key = " ".join(tiebreak.split())
    if not key:
        raise ValueError("paginate_query: tiebreak must name a unique key, e.g. 'id DESC'")
    terms = re.split(r",|\bORDER\s+BY\b", order_by, flags=re.IGNORECASE)
    if " ".join(terms[-1].split()).lower() == key.lower():
        return order_by
    return f"{order_by}, {key}"


def paginate_query(
    store: Any,
    *,
    select_cols: str,
    from_where: str,
    order_by: str,
    tiebreak: str,
    page: int,
    page_size: int,
    params: "list[Any] | tuple[Any, ...]" = (),
) -> tuple[list[Any], int]:
    """Run the shared COUNT(*)-then-SELECT…LIMIT/OFFSET pagination for the list
    pages (Phase 1: /runs, /workflows, /workflows/drafts, /audit).

    This is the single DRY home for the COUNT-then-LIMIT block that
    ``repos/tasks.py`` and ``repos/policy_decisions.py`` hand-rolled; all four
    Phase-1 list methods now call it instead of copy-pasting that block.

    Contract (identical to ``list_tasks`` / ``list_decisions``):
      * The COUNT(*) runs with the EXACT SAME ``from_where`` + ``params`` as the
        page SELECT — so any tenant/filter predicate baked into ``from_where``
        scopes BOTH ``total`` and the returned page (``total`` is the full,
        post-filter row count, never an over-count).
      * Placeholders use ``?`` (portable): ``PgStore._exec`` rewrites ``?``→``%s``
        for psycopg and ``TestStore._sql`` leaves ``?`` untouched, so the same
        SQL string works on both backends via ``store._fetchone`` / ``_fetchall``.

    Args:
      store:        a store exposing ``_conn()`` / ``_fetchone`` / ``_fetchall``
                    (``PgStore``).
      select_cols:  the projection for the page SELECT (e.g. ``"*"`` or an
                    explicit column list). NOT used by the COUNT.
      from_where:   ``"FROM <table> [JOIN…] [WHERE …]"`` — shared verbatim by both
                    queries so the predicate is applied identically.
      order_by:     the ``ORDER BY …`` clause for the page (the user-facing sort).
      tiebreak:     REQUIRED unique-key sort term (e.g. ``"id DESC"``), appended after
                    ``order_by`` so LIMIT/OFFSET slices are deterministic when the sort
                    keys tie (#1647: same ``updated_at`` ⇒ rows duplicated/skipped
                    across pages). Skipped when ``order_by`` already ends with it.
      page:         1-based page number (caller clamps to ``>= 1``).
      page_size:    rows per page (caller clamps to ``1..200``).
      params:       bound params for the WHERE in ``from_where`` (same order for
                    COUNT and page; LIMIT/OFFSET are appended internally).

    Returns:
      ``(rows, total)`` — ``rows`` is the raw fetched page (caller serialises),
      ``total`` is the exact post-filter COUNT(*) as an ``int``.

    Phase 2 (NOT done here — deliberately deferred): the secondary list endpoints
    (/inbox approvals, /sessions, /workers, worker-type proposals, recordings) are
    still unpaginated. When they migrate they should call THIS helper too (same
    envelope, same tenant-in-both-COUNT-and-page rule) — do not re-invent it.
    """
    order_by = _with_tiebreak(order_by, tiebreak)
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 200))
    offset = (page - 1) * page_size
    base_params = list(params)
    with store._conn() as c:
        count_row = store._fetchone(c, f"SELECT COUNT(*) AS n {from_where}", tuple(base_params))
        if count_row is None:
            total = 0
        else:
            # psycopg dict_row yields a mapping (``["n"]``); the positional fallback
            # (``[0]``) is defensive for any non-mapping row factory.
            total = count_row["n"] if hasattr(count_row, "keys") else count_row[0]
        rows = store._fetchall(
            c,
            f"SELECT {select_cols} {from_where} {order_by} LIMIT ? OFFSET ?",
            tuple([*base_params, page_size, offset]),
        )
    return rows, int(total)


_S = TypeVar("_S")


def select_backend(
    pg_factory: Callable[[str], _S],
    mem_factory: Callable[[], _S],
) -> _S:
    """Pick the store backend from the live ``AGENTOS_DB_URL`` — FAIL-CLOSED.

    Reads ``config.get_db_url()`` on every call (lazy / dynamic — monkeypatch-safe
    between tests). Returns ``pg_factory(dsn)`` for a Postgres URL. Otherwise:

      * In TEST mode (``config.is_test_mode()``), fall back to ``mem_factory()``
        (the in-memory backend tests legitimately use).
      * In NON-TEST mode, a non-Postgres DSN means the registry would silently
        serve EPHEMERAL in-memory seed in production. RAISE instead (mirrors
        ``store.PgStore.__init__``) so a misconfigured deploy fails loud, not
        silently lossy.

    Callers cache the result in their own module-level ``_store`` global and reset
    it via ``reset_store()``."""
    from services.api.config import get_db_url, is_test_mode

    db_url = get_db_url()
    if is_postgres_dsn(db_url):
        return pg_factory(db_url)
    if is_test_mode():
        return mem_factory()
    raise RuntimeError(
        "AGENTOS_DB_URL must be a postgresql:// URL for the registry stores "
        "(refusing to fall back to the in-memory backend outside test mode — it "
        "would silently serve ephemeral seed data). "
        f"Got: {db_url!r}. Format: postgresql://<user>:<pass>@<host>:5432/<db>"
    )
