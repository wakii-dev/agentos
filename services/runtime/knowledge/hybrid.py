"""Hybrid KB retrieval: pgvector ∪ Postgres full-text, fused with RRF (T-4).

ADR-0047 §2 / spec D-2. One parameterized SQL statement per leg; **every** filter
runs IN SQL so a chunk the caller may not see can never reach a prompt (D-6 — the
rejected alternative was filtering in Python, which is fail-open on a bug). The
visibility rules (visible tenant set · ``status='ready'`` · effective window ·
audience · applicability) are the ONE :mod:`kb_acl_predicates` fragment, shared with
the answer-cache re-check; the tenant set comes from
:func:`knowledge.tenant_scope.visible_tenants` (ADR-0067), never from input.

Vector leg runs inside the caller's transaction with
``SET LOCAL hnsw.iterative_scan = 'relaxed_order'`` so the HNSW scan keeps pulling
batches until ``LIMIT`` is satisfied *after* the filters — without it a selective
ACL filter silently returns fewer than ``top_k`` rows (pgvector ≥ 0.8, verified
against the pgvector README via Context7, 2026-10-07; cluster runs 0.8.2).

Module layout (TD-0708 — split by cohesion, this module stays the entry point):

* :mod:`._hybrid_sql` — the shared filter, the vector/FTS/support/scope statements
  and the bind builder;
* :mod:`._hybrid_fuse` — RRF (:data:`RRF_K`), lexical-support ranks, tenant
  precedence, TD-0330 leg champions, the rerank tail and the ``top_n`` cut (pure);
* :mod:`lexical_leg` — the full-text leg, minimum-should-match rule, query-text
  normalisation and the lexical-support probe (ONE owner for "which of the
  question's words does this passage contain, and is that enough?", incl. why a
  leg's ``LIMIT top_k`` pool cut must not be read as a support verdict,
  TD-0329/TD-0330);
* here — the I/O: running the legs on a connection (or a read replica, R-10),
  entity/lexical expansion, the support probe, scope attachment and
  :func:`hybrid_search`.

The private names of the split modules are re-exported below so existing
``hybrid.<name>`` imports keep working. Patch a function on the module that CALLS it:
``_run_leg`` / ``_run_search`` / ``_read_replica_configured`` /
``ENTITY_EXPANSION_ENABLED`` here, ``_rerank_tail`` on :mod:`._hybrid_fuse`.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Sequence

from . import lexical_leg, query_reaccent, tenant_scope
from ._hybrid_fuse import RRF_K, _fuse
from ._hybrid_fuse import _row_to_hit, _with_leg_champions  # noqa: F401 — re-export
from ._hybrid_sql import _FILTERS, _SELECT_COLS  # noqa: F401 — re-export (tests, docs)
from ._hybrid_sql import (
    _FTS_SQL,
    _SCOPE_SQL,
    _SUPPORT_SQL,
    _VECTOR_SQL,
    _params,
    _vector_literal,
)

logger = logging.getLogger(__name__)

# Entity-aware query expansion (spec kb-entity-layer R-7, T-7) kill-switch. Module
# constant, NOT config — a property of the retrieval design, flipped in code with a
# test proving the OFF path is byte-identical to pre-T-7 retrieval. What it adds, and
# why it can never widen visibility: :func:`_expansion_qtext`.
ENTITY_EXPANSION_ENABLED = True

#: Re-exported: the query-text normalisation of the lexical leg
#: (:mod:`lexical_leg`) is part of this module's long-standing public surface.
fts_query_text = lexical_leg.fts_query_text
MIN_SHOULD_MATCH = lexical_leg.MIN_SHOULD_MATCH


def _enable_iterative_scan(conn: Any, tenant_id: str) -> None:
    """Transaction-local HNSW iterative scan (pgvector ≥ 0.8).

    Degrades on an older extension (the GUC does not exist): the query still runs, it
    may just return fewer than ``top_k`` rows under a selective filter. A failed
    ``SET`` aborts the transaction in Postgres, so we roll back AND restore the
    transaction-local ``app.tenant`` GUC the caller set (the rollback would otherwise
    silently drop the RLS defense-in-depth scope). Only the driver's own error class
    is caught — anything else propagates.
    """
    import psycopg

    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL hnsw.iterative_scan = 'relaxed_order'")
    except psycopg.Error as exc:
        conn.rollback()
        from .rls import set_tenant_scope

        set_tenant_scope(conn, tenant_id)
        logger.warning(
            "hnsw.iterative_scan unavailable (pgvector < 0.8?); vector leg may "
            "under-return under ACL filters: %s", exc,
        )


def _run_leg(conn: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """Execute one retrieval statement and return its rows as plain dicts.

    The single place every hybrid statement goes through (both legs, the support
    probe, the scope lookup) — so a driver error surfaces from one seam."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _attach_scopes(conn: Any, params: dict[str, Any], hits: list[dict[str, Any]]) -> None:
    """Fill each hit's applicability scopes so the answer can label "Áp dụng cho".

    Reuses the caller's ``tenants`` bind (the visible set), so a parent document's
    scope rows — which live under the PARENT's tenant — are found too (ADR-0067).
    """
    doc_ids = sorted({h["document_id"] for h in hits})
    if not doc_ids:
        return
    rows = _run_leg(conn, _SCOPE_SQL, {"tenants": params["tenants"], "doc_ids": doc_ids})
    by_doc = {int(r["subject_id"]): [int(s) for s in (r["scope_ids"] or [])] for r in rows}
    for hit in hits:
        hit["scope_ids"] = by_doc.get(hit["document_id"], [])


def _expansion_qtext(conn: Any, tenant_id: str, query_text: str,
                     lexical_expansion: str = "") -> str:
    """Terms the LEXICAL leg may ALSO match on — ``''`` when there are none.

    Two sources, ONE bind (``exp_qtext``), because they are the same kind of thing: a
    way of matching MORE passages that must never reach the vector leg or the
    reranker (those two answer "is this passage about the question AS ASKED").

    * ENTITY-aware expansion (T-7), gated by :data:`ENTITY_EXPANSION_ENABLED`: the
      entities the question names (alias ⇄ canonical) plus the names of documents a
      1–2 hop ``thay_the``/``sua_doi`` walk reaches. Inside a SAVEPOINT, so a cluster
      that has NOT applied the entity migration (``kb_entity`` absent) degrades to
      base retrieval instead of aborting the caller's retrieval transaction.
    * ``lexical_expansion`` (R-7): the synonym/shorthand wording the dictionary adds,
      computed by the caller (:func:`retrieve.lexical_expansion_for`) — only it knows
      the employee's original question. Before R-7 that wording was appended to the
      QUERY, so it also went into the embedding and the reranker.

    Either source only widens the LEXICAL match the FTS statement still filters by
    ACL/scope/effectivity — expansion can add recall, never visibility.
    """
    terms: list[str] = []
    if ENTITY_EXPANSION_ENABLED and (query_text or "").strip():
        from .entity_store import expansion_terms

        try:
            with conn.cursor() as cur:
                cur.execute("SAVEPOINT kb_entity_expansion")
            terms = list(expansion_terms(conn, tenant_id, query_text))
            with conn.cursor() as cur:
                cur.execute("RELEASE SAVEPOINT kb_entity_expansion")
        except Exception as exc:  # noqa: BLE001 — degrade to base FTS; never break retrieval
            try:
                with conn.cursor() as cur:
                    cur.execute("ROLLBACK TO SAVEPOINT kb_entity_expansion")
            except Exception:  # noqa: BLE001 — savepoint may not exist (no open txn)
                pass
            logger.warning("entity-aware query expansion skipped (base FTS used): %s", exc)
            terms = []
    return " ".join(t for t in (*terms, lexical_expansion.strip()) if t)


def _lexical_support_rows(
    conn: Any, *, params: dict[str, Any], qtext: str,
    vector_rows: list[dict[str, Any]], fts_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Ask the lexical leg's own rule about the VECTOR leg's candidates.

    The leg answers the rule only for the ``top_k`` densest term covers, so a passage
    the vector leg nominated goes unasked and ``kb_answer`` reads its missing
    ``fts_rank`` as "no lexical support". This closes that gap for exactly those ids —
    never for the corpus at large, and never for a chunk the leg already ranked (full
    rationale: :mod:`lexical_leg`).
    """
    ids = lexical_leg.ids_to_probe(vector_rows, fts_rows, qtext=qtext)
    if not ids:
        return []
    from .metrics import measure_retrieval

    with measure_retrieval(path="hybrid_lexical_support"):
        return _run_leg(conn, _SUPPORT_SQL, {**params, "qtext": qtext,
                                             "min_match": MIN_SHOULD_MATCH,
                                             "support_ids": ids})


def _reaccented_vector_rows(
    conn: Any, *, params: dict[str, Any], query_text: str,
    embed: Callable[[str], Sequence[float]] | None,
    vector_rows: list[dict[str, Any]], fts_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """R-8: an UNACCENTED question also searches the vector leg in the corpus's script.

    The lexical leg is script-blind already (``kb_unaccent`` on both sides); the
    vector leg is not. :func:`query_reaccent.restore` re-spells the question from
    the lexical leg's own candidates, and that second vector search is UNIONED with
    the first (:func:`query_reaccent.merge_vector_rows`). No ``embed`` (callers that
    pass a vector only), an accented question, or nothing to restore ⇒ ``vector_rows``
    unchanged — the pre-R-8 statement sequence. Rationale: :mod:`query_reaccent`.
    """
    if embed is None or not query_reaccent.is_unaccented(query_text):
        return vector_rows
    restored = query_reaccent.restore(query_text, query_reaccent.passages_of(fts_rows))
    if restored == query_text:
        return vector_rows
    from .metrics import measure_retrieval

    with measure_retrieval(path="hybrid_vector_reaccent"):
        extra = _run_leg(conn, _VECTOR_SQL,
                         {**params, "qvec": _vector_literal(embed(restored))})
    return query_reaccent.merge_vector_rows(vector_rows, extra, top_k=params["top_k"])


def _run_search(
    conn: Any,
    *,
    tenant_id: str,
    params: dict[str, Any],
    query_vector: Sequence[float],
    query_text: str,
    top_n: int,
    lexical_expansion: str = "",
    embed: Callable[[str], Sequence[float]] | None = None,
) -> list[dict[str, Any]]:
    """Run both legs + RRF + scope-attach on ONE connection (read-only).

    Extracted from :func:`hybrid_search` so the SAME sequence runs whether the
    connection is the caller's or a read replica — identical behaviour either way."""
    from .metrics import measure_retrieval

    _enable_iterative_scan(conn, tenant_id)
    with measure_retrieval(path="hybrid_vector"):
        vector_rows = _run_leg(conn, _VECTOR_SQL, {**params, "qvec": _vector_literal(query_vector)})
    exp_qtext = _expansion_qtext(conn, tenant_id, query_text, lexical_expansion)
    qtext = fts_query_text(query_text)
    with measure_retrieval(path="hybrid_fts"):
        fts_rows = _run_leg(conn, _FTS_SQL, {**params, "qtext": qtext,
                                             "min_match": MIN_SHOULD_MATCH,
                                             "exp_qtext": exp_qtext})
    vector_rows = _reaccented_vector_rows(
        conn, params=params, query_text=query_text, embed=embed,
        vector_rows=vector_rows, fts_rows=fts_rows)
    support_rows = _lexical_support_rows(
        conn, params=params, qtext=qtext, vector_rows=vector_rows, fts_rows=fts_rows)
    hits = _fuse(vector_rows, fts_rows, top_n=top_n, home_tenant=tenant_id,
                 visible=params["tenants"], support_rows=support_rows,
                 support_rank=lexical_leg.support_rank(params["top_k"]),
                 query_text=query_text)
    _attach_scopes(conn, params, hits)
    return hits


def _read_replica_configured() -> bool:
    """True when a distinct read replica is configured (``settings.db_read_url``), R-10.

    SAFE because retrieval reads ONLY KB *content* tables (kb_chunk / kb_document /
    kb_collection / kb_document_audience / kb_applicability / kb_entity) — all written
    by the admin INGESTION pipeline in a DIFFERENT request, NEVER by a chat turn (which
    writes conversation / guard / audit rows). So retrieval needs no read-your-writes
    against the caller's open transaction and is safe on a replica. Returns False in the
    test suite and any deploy without ``db_read_url`` ⇒ retrieval runs on the caller's
    connection, byte-identical to pre-R-10. NOTE: ``db_read_url`` must only be set for
    serving pods that retrieve ALREADY-COMMITTED content — never a context that ingests
    then retrieves in one uncommitted transaction (that WOULD need read-your-writes)."""
    try:
        from services.runtime.db_scaling import resolve_read_dsn

        return bool(resolve_read_dsn())
    except Exception:  # noqa: BLE001 - config import must never break retrieval
        return False


def _search_on_replica(
    *,
    tenant_id: str,
    params: dict[str, Any],
    query_vector: Sequence[float],
    query_text: str,
    top_n: int,
    fallback_conn: Any,
    lexical_expansion: str = "",
    embed: Callable[[str], Sequence[float]] | None = None,
) -> list[dict[str, Any]]:
    """Run the read-only legs on a read-replica connection (R-10).

    Fail-safe: any error OPENING the replica connection falls back to the caller's
    connection (today's path). A query error AFTER open propagates (never swallowed —
    §13). The tenant RLS scope is (re)set on the replica for defense-in-depth."""
    from services.runtime.db_scaling import read_connection

    from .rls import set_tenant_scope

    try:
        cm = read_connection()
        rconn = cm.__enter__()
    except Exception as exc:  # noqa: BLE001 - replica unavailable → caller connection
        logger.warning("retrieval read replica unavailable; using caller connection: %s", exc)
        return _run_search(fallback_conn, tenant_id=tenant_id, params=params,
                           query_vector=query_vector, query_text=query_text,
                           top_n=top_n, lexical_expansion=lexical_expansion,
                           embed=embed)
    try:
        set_tenant_scope(rconn, tenant_id)  # RLS defense-in-depth on the replica too
        hits = _run_search(rconn, tenant_id=tenant_id, params=params,
                           query_vector=query_vector, query_text=query_text,
                           top_n=top_n, lexical_expansion=lexical_expansion,
                           embed=embed)
    except BaseException as exc:
        try:
            cm.__exit__(type(exc), exc, exc.__traceback__)
        except Exception:  # noqa: BLE001 - teardown error must not mask the real one
            pass
        raise
    else:
        cm.__exit__(None, None, None)
    return hits


def hybrid_search(
    conn: Any,
    *,
    tenant_id: str,
    query_text: str,
    query_vector: Sequence[float],
    groups: Sequence[str],
    roles: Sequence[str],
    scope_ids: Sequence[int] | None = None,
    collection_name: str | None = None,
    top_k: int = 20,
    top_n: int = 5,
    lexical_expansion: str = "",
    embed: Callable[[str], Sequence[float]] | None = None,
) -> list[dict[str, Any]]:
    """Run both legs + RRF and return at most ``top_n`` fused hits.

    ``embed`` (R-8, optional) is the query embedder ``query_vector`` came from; given
    it, an unaccented question also searches the vector leg re-spelt in the corpus's
    script (:func:`_reaccented_vector_rows`). Omitted ⇒ pre-R-8 behaviour.

    The caller owns the connection/transaction and must have set the tenant RLS
    scope. Read-only: nothing here commits.

    ``lexical_expansion`` (R-7) is extra wording — synonyms/shorthand — that may ADD
    lexical matches and must NOT influence the vector leg or the reranker; it joins the
    entity terms in the one ``exp_qtext`` bind (:func:`_expansion_qtext`). ``query_text``
    stays the question AS ASKED: what the reranker scores, and what ``query_vector``
    was embedded from.

    R-10: when a read replica is configured (``settings.db_read_url``) the read-only
    legs run on a REPLICA connection to spare the primary — safe because retrieval
    reads only committed KB content (see :func:`_read_replica_configured`), with a
    fail-safe fall back to ``conn`` if the replica cannot be opened. With no replica
    configured it runs on ``conn``, byte-identical to pre-R-10.

    Raises ``ValueError`` on an empty ``tenant_id`` (fail-closed: no tenant ⇒ no
    visible set ⇒ no retrieval).
    """
    if not tenant_id:
        raise ValueError("hybrid_search requires a non-empty tenant_id (fail-closed)")
    top_k = max(1, int(top_k))
    # ADR-0067: the reader's visible tenant set (own tenant + active ancestors),
    # resolved ONCE on the caller's connection — before the replica branch, so both
    # paths filter on exactly the same set. Derived from identity, never from input.
    visible = tenant_scope.visible_tenants(conn, tenant_id)
    params = _params(
        tenants=visible, groups=groups, roles=roles, scope_ids=scope_ids,
        collection_name=collection_name, top_k=top_k,
    )
    if _read_replica_configured():
        return _search_on_replica(
            tenant_id=tenant_id, params=params, query_vector=query_vector,
            query_text=query_text, top_n=top_n, fallback_conn=conn,
            lexical_expansion=lexical_expansion, embed=embed,
        )
    return _run_search(
        conn, tenant_id=tenant_id, params=params, query_vector=query_vector,
        query_text=query_text, top_n=top_n, lexical_expansion=lexical_expansion,
        embed=embed,
    )


__all__ = ["ENTITY_EXPANSION_ENABLED", "MIN_SHOULD_MATCH", "RRF_K",
           "fts_query_text", "hybrid_search"]
