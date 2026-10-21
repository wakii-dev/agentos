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

Full-text leg, minimum-should-match rule, query-text normalisation and the
lexical-support probe all live in :mod:`lexical_leg` — ONE owner for "which of the
question's words does this passage contain, and is that enough?", documented at
length there (incl. why a leg's ``LIMIT top_k`` pool cut must not be read as a
support verdict, TD-0329/TD-0330). This module keeps the vector leg, the fusion and
the entry point.

Fusion is Reciprocal Rank Fusion with the conventional ``k = 60`` constant:
``score = Σ 1 / (k + rank)`` over the legs a chunk appears in. Deterministic:
ties break on ``chunk_id`` ascending, and both legs order deterministically too.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from . import lexical_leg, rerank, tenant_scope
from .kb_acl_predicates import KB_ACL_PREDICATES, KB_CHUNK_FROM

logger = logging.getLogger(__name__)

# Conventional RRF constant (Cormack et al.); pgvector's hybrid-search example uses
# the same value. Module constant, not config: changing it changes ranking semantics.
RRF_K = 60

# Entity-aware query expansion (spec kb-entity-layer R-7, T-7) kill-switch. Module
# constant, NOT config — a property of the retrieval design, flipped in code with a
# test proving the OFF path is byte-identical to pre-T-7 retrieval. What it adds, and
# why it can never widen visibility: :func:`_expansion_qtext`.
ENTITY_EXPANSION_ENABLED = True

#: Re-exported: the query-text normalisation of the lexical leg
#: (:mod:`lexical_leg`) is part of this module's long-standing public surface.
fts_query_text = lexical_leg.fts_query_text
MIN_SHOULD_MATCH = lexical_leg.MIN_SHOULD_MATCH

_SELECT_COLS = (
    "c.id AS chunk_id, c.document_id, c.text, c.section_path, c.page_from, "
    "d.doc_code, d.title, d.effective_from, d.effective_to, col.tenant_id"
)

# Shared, fully static filter predicate (named placeholders only), applied identically
# to BOTH legs. The visibility part is the ONE ``kb_acl_predicates`` fragment the
# answer-cache re-check also runs (TD-0314); it binds ``tenants`` — the visible set
# (ADR-0067), one element for a tenant with no parent (same selectivity as ``=``).
_FILTERS = f"""{KB_CHUNK_FROM}
    WHERE {KB_ACL_PREDICATES}
      AND (%(collection)s::text IS NULL OR col.name = %(collection)s::text)
"""

_VECTOR_SQL = f"""
    SELECT {_SELECT_COLS},
           1 - (c.embedding <=> %(qvec)s::vector) AS leg_score
    {_FILTERS}
      AND c.embedding IS NOT NULL
    ORDER BY c.embedding <=> %(qvec)s::vector, c.id
    LIMIT %(top_k)s
"""

# The lexical leg's two statements are BUILT by :mod:`lexical_leg` from the
# filters above: the leg itself (entity expansion included) and the
# lexical-support probe that asks the leg's own minimum-should-match rule about a
# candidate the leg did not rank. One owner for the rule ⇒ filter and probe
# cannot drift apart.
_FTS_SQL = lexical_leg.leg_sql(_SELECT_COLS, _FILTERS)
_SUPPORT_SQL = lexical_leg.probe_sql(_SELECT_COLS, _FILTERS)

#: Applicability scopes of the hit documents. The tenant predicate is the SAME visible
#: set as ``_FILTERS`` (ADR-0067): a parent document's ``kb_applicability`` rows live
#: under the PARENT's tenant, so a single-tenant predicate here would return
#: ``scope_ids=[]`` for every parent hit — and ``kb_scope.resolve_from_candidates``
#: reads an unlabelled candidate as "no visible scope" ⇒ ``no_evidence``.
_SCOPE_SQL = """
    SELECT subject_id, array_agg(scope_id ORDER BY scope_id) AS scope_ids
    FROM kb_applicability
    WHERE subject_kind = 'document' AND tenant_id = ANY(%(tenants)s::text[])
      AND subject_id = ANY(%(doc_ids)s::bigint[])
    GROUP BY subject_id
"""


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(str(float(v)) for v in vector) + "]"


def _params(
    *, tenants: Sequence[str], groups: Sequence[str], roles: Sequence[str],
    scope_ids: Sequence[int] | None, collection_name: str | None, top_k: int,
) -> dict[str, Any]:
    return {
        "tenants": [str(t) for t in tenants],
        "groups": [str(g) for g in groups or []],
        "roles": [str(r) for r in roles or []],
        "scope_ids": [int(s) for s in scope_ids] if scope_ids else None,
        "collection": collection_name,
        "top_k": top_k,
    }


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


def _row_to_hit(row: dict[str, Any]) -> dict[str, Any]:
    eff_from = row.get("effective_from")
    eff_to = row.get("effective_to")
    return {
        "chunk_id": int(row["chunk_id"]),
        "document_id": int(row["document_id"]),
        "text": row["text"],
        "section_path": row.get("section_path") or "",
        "page_from": row.get("page_from"),
        "doc_code": row.get("doc_code"),
        "title": row.get("title") or "",
        # Which tenant OWNS this passage (ADR-0067): the reader's own tenant or an
        # ancestor. Additive key — needed by ``tenant_scope.apply_precedence`` and by
        # any consumer labelling a holding-company source.
        "tenant_id": row.get("tenant_id") or "",
        "effective_from": eff_from.isoformat() if eff_from else None,
        "effective_to": eff_to.isoformat() if eff_to else None,
        "score": 0.0,
        "vector_rank": None,
        "fts_rank": None,
        "vector_score": None,
        "fts_score": None,
        "scope_ids": [],
    }


def _run_leg(conn: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _fuse(
    vector_rows: list[dict[str, Any]], fts_rows: list[dict[str, Any]], *, top_n: int,
    home_tenant: str = "", visible: Sequence[str] = (),
    support_rows: Sequence[dict[str, Any]] = (), support_rank: int | None = None,
    query_text: str = "",
) -> list[dict[str, Any]]:
    """Reciprocal Rank Fusion over the two legs (k = :data:`RRF_K`), then, in order:

    1. ``support_rows`` (:func:`_lexical_support_rows`): candidates the lexical leg did
       not return but which satisfy :data:`lexical_leg.SUPPORTED` get the one constant
       ``fts_rank = support_rank`` — visible as supported, no invented lexical order;
    2. D-2 tenant precedence (:func:`tenant_scope.apply_precedence`, ``home_tenant`` /
       ``visible``) — a no-op with no ancestor in ``visible``;
    3. leg champions (TD-0330, :func:`_with_leg_champions`);
    4. the semantic rerank tier (:func:`_rerank_tail`, R-1) — RRF ranks by leg
       POSITION, so the reranker goes last, after visibility, before the cut (rank 6
       must be able to reach the top 5); off ⇒ no-op;
    5. the ``top_n`` cut.
    """
    hits: dict[int, dict[str, Any]] = {}
    for rank, row in enumerate(vector_rows, start=1):
        hit = hits.setdefault(int(row["chunk_id"]), _row_to_hit(row))
        hit["vector_rank"] = rank
        hit["vector_score"] = float(row["leg_score"]) if row.get("leg_score") is not None else None
        hit["score"] += 1.0 / (RRF_K + rank)
    for rank, row in enumerate(fts_rows, start=1):
        hit = hits.setdefault(int(row["chunk_id"]), _row_to_hit(row))
        hit["fts_rank"] = rank
        hit["fts_score"] = float(row["leg_score"]) if row.get("leg_score") is not None else None
        hit["score"] += 1.0 / (RRF_K + rank)
    if support_rows and support_rank is not None:
        for row in support_rows:
            # Never a NEW candidate: the probe is only ever asked about ids a leg
            # already nominated, and a chunk the lexical leg DID rank keeps its rank.
            hit = hits.get(int(row["chunk_id"]))
            if hit is None or hit["fts_rank"] is not None:
                continue
            hit["fts_rank"] = support_rank
            hit["fts_score"] = (float(row["leg_score"])
                                if row.get("leg_score") is not None else None)
            hit["score"] += 1.0 / (RRF_K + support_rank)
    # Equal RRF scores break toward the reader's OWN tenant before chunk_id (D-2);
    # with a single visible tenant every rank is 0 and the key is unchanged.
    ordered = sorted(
        hits.values(),
        key=lambda h: (-h["score"],
                       tenant_scope.precedence_rank(h.get("tenant_id"), home_tenant, visible),
                       h["chunk_id"]),
    )
    ordered = tenant_scope.apply_precedence(
        ordered, home_tenant=home_tenant, visible=visible)
    ordered = _with_leg_champions(ordered, vector_rows, fts_rows, top_n=top_n)
    ordered = _rerank_tail(ordered, query_text=query_text)  # R-1, before the cut
    return ordered[: max(1, int(top_n))]


def _with_leg_champions(
    ordered: list[dict[str, Any]], vector_rows: Sequence[dict[str, Any]],
    fts_rows: Sequence[dict[str, Any]], *, top_n: int,
) -> list[dict[str, Any]]:
    """TD-0330 leg champions on the v2 fusion (kb-v2-port R-4): each leg's rank-1 —
    which RRF can push past ``top_n`` when the other leg never saw it — takes the slot
    of the lowest-fused non-champion in the first ``top_n`` (cap and fused order kept;
    the displaced hit heads the remainder). After precedence (a dropped champion stays
    dropped), before the rerank tail (which then has the last word on order)."""
    cap = max(1, int(top_n))
    present = {h["chunk_id"]: h for h in ordered}
    champions = {int(leg[0]["chunk_id"]) for leg in (vector_rows, fts_rows) if leg}
    top, rest = list(ordered[:cap]), list(ordered[cap:])
    displaced: list[dict[str, Any]] = []
    for champ in sorted((champions & present.keys()) - {h["chunk_id"] for h in top}):
        tail = [i for i, h in enumerate(top) if h["chunk_id"] not in champions]
        if not tail:
            break
        displaced.append(top[tail[-1]])
        top[tail[-1]] = present[champ]
        rest = [h for h in rest if h["chunk_id"] != champ]
    if not displaced:
        return ordered
    top.sort(key=lambda h: (-h["score"], h["chunk_id"]))
    displaced.sort(key=lambda h: (-h["score"], h["chunk_id"]))
    return top + displaced + rest


def _rerank_tail(ordered: list[dict[str, Any]], *, query_text: str) -> list[dict[str, Any]]:
    """The rerank tier (:func:`rerank.rerank_hits`, T-8) — one named step so the order
    of the fusion pipeline is testable; ``off``/degraded ⇒ ``ordered`` unchanged."""
    return rerank.rerank_hits(ordered, query_text=query_text)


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
    """Terms the LEXICAL leg may ALSO match on (``''`` if none) — ONE bind, ``exp_qtext``.

    Two sources, never sent to the vector leg or the reranker (those score the question
    AS ASKED): ENTITY expansion (T-7, :data:`ENTITY_EXPANSION_ENABLED`; alias ⇄
    canonical + documents a 1–2 hop ``thay_the``/``sua_doi`` walk reaches; inside a
    SAVEPOINT so a cluster without ``kb_entity`` degrades to base retrieval), and the
    caller's ``lexical_expansion`` (R-7, :func:`retrieve.lexical_expansion_for`: the
    dictionary's synonym/shorthand wording). Both only widen a match the FTS statement
    still filters by ACL/scope/effectivity — recall, never visibility.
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


def _run_search(
    conn: Any,
    *,
    tenant_id: str,
    params: dict[str, Any],
    query_vector: Sequence[float],
    query_text: str,
    top_n: int,
    lexical_expansion: str = "",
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
                           top_n=top_n, lexical_expansion=lexical_expansion)
    try:
        set_tenant_scope(rconn, tenant_id)  # RLS defense-in-depth on the replica too
        hits = _run_search(rconn, tenant_id=tenant_id, params=params,
                           query_vector=query_vector, query_text=query_text,
                           top_n=top_n, lexical_expansion=lexical_expansion)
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
) -> list[dict[str, Any]]:
    """Run both legs + RRF and return at most ``top_n`` fused hits.

    The caller owns the connection/transaction and must have set the tenant RLS
    scope. Read-only: nothing here commits.

    ``lexical_expansion`` (R-7) may ADD lexical matches only (:func:`_expansion_qtext`);
    ``query_text`` stays the question AS ASKED — what the reranker scores and what
    ``query_vector`` was embedded from.

    R-10: with a read replica configured (``settings.db_read_url``) the read-only legs
    run on the REPLICA (committed KB content only, :func:`_read_replica_configured`),
    falling back to ``conn`` if it cannot be opened; without one, on ``conn``.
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
            lexical_expansion=lexical_expansion,
        )
    return _run_search(
        conn, tenant_id=tenant_id, params=params, query_vector=query_vector,
        query_text=query_text, top_n=top_n, lexical_expansion=lexical_expansion,
    )


__all__ = ["ENTITY_EXPANSION_ENABLED", "MIN_SHOULD_MATCH", "RRF_K",
           "fts_query_text", "hybrid_search"]
