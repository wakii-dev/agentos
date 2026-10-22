"""Persistence for ``kb_shorthand`` — the admin-editable chat-shorthand dictionary.

ONE DOOR to the table: the active-rows read behind
:func:`services.runtime.ai.kb_query_norm.shorthand_map`, the admin CRUD behind
``routes_kb_shorthand``, and the HITL mining that turns refused questions into
proposals all live here, so the runtime and the API cannot drift into two dialects
of the same table.

Split out of :mod:`services.runtime.ai.kb_query_norm` for the 500-LOC budget, NOT a
second surface: ``kb_query_norm`` owns the dictionary semantics + cache and delegates
every statement here. Every write is audited in its own transaction (R-13).

Contract notes:

* every statement is parameterized and tenant-scoped. ``tenant_id IS NULL`` is the
  SHARED dictionary (the migration seed); a tenant row with the same ``term``
  OVERRIDES it for that tenant only;
* writes are TENANT-SCOPED by construction (``WHERE tenant_id = %s`` never matches
  a shared row): one tenant's admin must not rewrite the wording another tenant's
  questions are normalised with;
* a row promoted to ``active`` must carry a non-empty expansion (checked here AND
  by a DB CHECK) — an active entry expanding to nothing would silently delete
  words from a question;
* mining writes ``status='proposed'`` only (refusal mining: EMPTY expansion, D-4
  HITL; synonym mining R-27: the other wording) — never applied until a human acts;
* statements against ``kb_shorthand`` ONLY; which refusals are worth mining is policy
  in :func:`~services.runtime.ai.kb_synonym_mining.unanswered_questions` (R-5).
"""
from __future__ import annotations

import logging
from contextlib import AbstractContextManager
from typing import Any, Sequence

# Vocabulary (``status`` / ``source`` / ``kind``) is owned by the schema that
# enforces it — ``migrations/kb_shorthand`` (kb-v2-port T-2) — and re-exported here so
# ``kb_shorthand_store.*`` stays the one import surface for the API shell and tests.
# Re-spelling the tuples here would be a second vocabulary that could drift from the
# DDL's CHECK. ``abbreviation`` REPLACES the matched word; ``synonym`` is ADDED to
# the retrieval query (R-8). ``DEFAULT_KIND`` is the column DEFAULT.
from services.runtime.migrations.kb_shorthand import (
    DEFAULT_KIND,
    KIND_ABBREVIATION,
    KIND_SYNONYM,
    KINDS,
    SOURCES,
    STATUSES,
)

logger = logging.getLogger("agentos.runtime.ai.kb_shorthand_store")

#: Redacted example question kept with a proposal so the admin can tell what the
#: token meant. ``kb_unanswered.question_redacted`` is already redacted (ADR-0050
#: §5), so no raw user text reaches this column.
NOTE_CHARS = 300

#: Admin list page size + hard ceiling (bounded admin pagination, ADR-0007).
LIST_LIMIT = 200
MAX_LIST_LIMIT = 500

#: Mining bounds (a window, not the table). A candidate is 2..24 LETTERS ONLY (tsv
#: lexemes are unaccented + lower-case) — measured on the local backlog, pinned by
#: ``test_kb_shorthand.py::test_only_letters_only_tokens_are_proposed``.
MINE_LOOKBACK = 500
MINE_MAX_PROPOSALS = 50
MINE_MIN_LEN = 2
MINE_MAX_LEN = 24

#: Tokens that are artefacts of MASKING, not of how an employee writes: the
#: injection scrubber's ``[REDACTED]`` survives tokenisation as ``redacted`` (evidence:
#: ``test_kb_shorthand.py::test_masking_artefacts_are_not_proposed``). PII sentinels
#: ``«NAME_1»`` yield no ``simple`` lexeme, so they need no entry.
MASK_ARTEFACT_TOKENS = ("redacted",)

#: Admin CRUD / RETURNING columns. ``group_id`` is NOT here: it is set by the
#: migration (``migrations/kb_shorthand_group``), read only by the retrieval path
#: (:func:`active_rows`), never written through the admin door.
_COLUMNS = ("id", "tenant_id", "term", "expansion", "kind", "status", "source",
            "note", "created_by", "source_document_id", "created_at", "updated_at")
_SELECT = ", ".join(_COLUMNS)

#: Conflict policy on ``(coalesce(tenant_id,''), term)``. ``upsert`` = the admin's
#: deliberate edit (API or bulk import R-18). ``keep`` = never touch an existing row,
#: so a HUMAN DECISION survives a re-run (every machine proposer uses it).
CONFLICT_UPSERT = "upsert"
CONFLICT_KEEP = "keep"
CONFLICTS = (CONFLICT_UPSERT, CONFLICT_KEEP)

_ON_CONFLICT = {
    # ``source_document_id`` is coalesced, not overwritten: losing it on an admin
    # edit would orphan "đề xuất từ văn bản nào" on the review screen.
    CONFLICT_UPSERT: (
        "DO UPDATE SET expansion = EXCLUDED.expansion, kind = EXCLUDED.kind, "
        "    status = EXCLUDED.status, note = EXCLUDED.note, "
        "    source_document_id = coalesce(EXCLUDED.source_document_id, "
        "                                  kb_shorthand.source_document_id), "
        "    updated_at = NOW()"
    ),
    CONFLICT_KEEP: "DO NOTHING",
}


def connection() -> AbstractContextManager[Any]:
    """A pooled ``dict_row`` connection for a caller that has none.

    The KB cascade normalises a question inside ``KbTurn.__post_init__``, which
    takes no connection, so the dictionary read has to serve itself one. Uses the
    repo's single pooled door (``db_pool.pooled_connection``); a non-Postgres DSN
    raises so the caller degrades to the in-code dictionary instead of silently
    reading nothing."""
    from services.api.config import get_db_url
    from services.runtime._store_base import is_postgres_dsn
    from services.runtime.db_pool import pooled_connection

    dsn = get_db_url()
    if not is_postgres_dsn(dsn):
        raise RuntimeError(f"kb_shorthand needs a postgresql:// DSN, got {dsn!r}")
    return pooled_connection(dsn)


def _clamp(limit: Any) -> int:
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return LIST_LIMIT
    return max(1, min(value, MAX_LIST_LIMIT))


def _invalidate() -> None:
    """Drop the cached dictionary AFTER a committed write (best-effort)."""
    from .kb_query_norm import invalidate_cache

    invalidate_cache()


#: ``audit_events.event_type`` of every dictionary write (R-13). One row per BATCH on
#: the same connection BEFORE the commit: write and record land or roll back together
#: (same rule as ``api/_devices_shapes.audit``).
AUDIT_WRITE = "kb.shorthand.write"
AUDIT_REVIEW = "kb.shorthand.review"
#: Terms listed in one audit payload; a bulk import beyond this records the count.
AUDIT_MAX_TERMS = 200


def _audit(cur: Any, tenant_id: str, actor: str, event_type: str,
           payload: dict[str, Any]) -> None:
    """One ``audit_events`` row in the caller's transaction (shared term → head office)."""
    from psycopg.types.json import Jsonb
    from services.runtime.tenant_stamp import HO_TENANT  # TD-1207: never tenant ''
    cur.execute(
        "INSERT INTO audit_events (run_id, actor, event_type, payload_json, "
        "created_at, tenant_id) VALUES (NULL, %s, %s, %s, NOW(), %s)",
        (actor or "system", event_type, Jsonb(payload), tenant_id or HO_TENANT),
    )


# ── reads ────────────────────────────────────────────────────────────────────


def active_rows(conn: Any, tenant_id: str | None) -> list[dict[str, Any]]:
    """ACTIVE rows visible to ``tenant_id``: shared first, tenant rows LAST.

    The order is the resolution rule — the caller builds a dict in this order, so
    a tenant override lands on top of the shared expansion for the same term.
    ``kind`` travels with every row: it decides whether the term REPLACES the
    matched word or is ADDED to the query (R-8), so dropping it here would make
    the two behave alike — silently, and in the direction that loses the original
    wording. ``tenant_id`` travels so the caller can tell an override from a shared
    row (R-23 / ADR-0072 §4 — a synonym override must not re-link the shared
    cluster); synonym GROUP membership is the connected component of the
    ``(term, expansion)`` edges, computed in :func:`kb_query_norm.expand_query`."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT tenant_id, term, expansion, kind FROM kb_shorthand "
            "WHERE status = 'active' AND (tenant_id IS NULL OR tenant_id = %s) "
            "ORDER BY (tenant_id IS NULL) DESC, term",
            (tenant_id,),
        )
        return [dict(r) for r in cur.fetchall()]


def list_shorthand(
    conn: Any, tenant_id: str, *, status: str | None = None, kind: str | None = None,
    limit: int = LIST_LIMIT,
) -> list[dict[str, Any]]:
    """Rows visible to ``tenant_id`` (shared + own) for the admin screen.

    Ordered by ``term``, shared row before its tenant override, so a reviewer sees
    the pair together. ``status`` is the review worklist filter, ``kind`` the
    "viết tắt vs đồng nghĩa" tab (R-8)."""
    clauses = ""
    params: list[Any] = [tenant_id]
    if status:
        clauses += " AND status = %s"
        params.append(status)
    if kind:
        clauses += " AND kind = %s"
        params.append(kind)
    params.append(_clamp(limit))
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_SELECT} FROM kb_shorthand "
            f"WHERE (tenant_id IS NULL OR tenant_id = %s){clauses} "
            "ORDER BY term, (tenant_id IS NULL) DESC LIMIT %s",
            tuple(params),
        )
        return [dict(r) for r in cur.fetchall()]


def get_shorthand(conn: Any, tenant_id: str, row_id: int) -> dict[str, Any] | None:
    """One row visible to ``tenant_id`` (shared or own), or ``None``.

    Lets the route tell "no such row" (404) from "that is a shared row, create a
    tenant override instead" (409) without a second query shape."""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_SELECT} FROM kb_shorthand "
            "WHERE id = %s AND (tenant_id IS NULL OR tenant_id = %s)",
            (int(row_id), tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def terms_for(conn: Any, tenant_id: str, terms: Sequence[str]) -> dict[str, dict[str, Any]]:
    """``{term: row}`` for the tenant's OWN rows among ``terms`` (bulk preview).

    Own-tenant only on purpose: a shared term the tenant has not overridden yet is
    NEW here, because importing it creates a tenant row beside the shared one. Lets
    the R-18 preview tell "thêm mới" from "ghi đè nghĩa đang dùng" before anything
    is written."""
    wanted = [t for t in {str(x or "").strip().lower() for x in terms} if t]
    if not wanted:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_SELECT} FROM kb_shorthand "
            "WHERE tenant_id = %s AND term = ANY(%s::text[])",
            (tenant_id, wanted),
        )
        return {str(r["term"]): dict(r) for r in cur.fetchall()}


# ── writes ───────────────────────────────────────────────────────────────────


def _prepared(
    row: Any, *, status: str, kind_default: str, source_document_id: int | None,
) -> tuple[str, str, str, str, int | None]:
    """One validated ``(term, expansion, kind, note, source_document_id)`` tuple."""
    data = dict(row or {})
    term = str(data.get("term") or "").strip().lower()
    expansion = str(data.get("expansion") or "").strip()
    kind = (str(data.get("kind") or kind_default) or kind_default).strip()
    doc_id = data.get("source_document_id", source_document_id)
    if not term:
        raise ValueError("term không được rỗng")
    if status == "active" and not expansion:
        raise ValueError(f"một mục 'active' phải có expansion (term={term!r})")
    if kind not in KINDS:
        raise ValueError(f"kind phải thuộc {KINDS}, nhận {kind!r}")
    return (term, expansion, kind, str(data.get("note") or "")[:NOTE_CHARS],
            int(doc_id) if doc_id else None)


def write_rows(
    conn: Any, tenant_id: str, rows: Sequence[Any], *, status: str = "active",
    source: str = "admin", created_by: str = "", kind: str = DEFAULT_KIND,
    conflict: str = CONFLICT_UPSERT, source_document_id: int | None = None,
) -> list[dict[str, Any]]:
    """Write a batch of TENANT-scoped rows in ONE transaction — the single writer.

    Every write to the dictionary comes through here: the admin API, the bulk import
    (R-18), refusal mining and synonym mining (R-27). ``status`` / ``source`` are
    BATCH decisions, not per-row fields, because they are the safety property of
    this table: a machine proposer must not be one typo away from writing an
    ``active`` entry nobody reviewed. EVERY row is validated BEFORE the first
    INSERT, so one bad row in an import file cannot leave half the file in the
    dictionary (R-18 "không ghi nửa vời"). Returns the rows that LANDED — with
    ``conflict='keep'`` an existing term yields nothing, which is how a re-run
    proposes only what is new.
    """
    if status not in STATUSES:
        raise ValueError(f"status phải thuộc {STATUSES}, nhận {status!r}")
    if source not in SOURCES:
        raise ValueError(f"source phải thuộc {SOURCES}, nhận {source!r}")
    if conflict not in CONFLICTS:
        raise ValueError(f"conflict phải thuộc {CONFLICTS}, nhận {conflict!r}")
    prepared = [_prepared(r, status=status, kind_default=kind,
                          source_document_id=source_document_id) for r in rows]
    landed: list[dict[str, Any]] = []
    with conn.cursor() as cur:
        for term, expansion, row_kind, note, doc_id in prepared:
            cur.execute(
                "INSERT INTO kb_shorthand (tenant_id, term, expansion, kind, status, "
                "source, note, created_by, source_document_id) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (coalesce(tenant_id, ''), term) "
                f"{_ON_CONFLICT[conflict]} RETURNING {_SELECT}",
                (tenant_id, term, expansion, row_kind, status, source, note,
                 created_by, doc_id),
            )
            row = cur.fetchone()
            if row is not None:
                landed.append(dict(row))
        if landed:
            _audit(cur, tenant_id, created_by, AUDIT_WRITE, {
                "source": source, "status": status, "conflict": conflict,
                "count": len(landed),
                "terms": [str(r["term"]) for r in landed][:AUDIT_MAX_TERMS],
            })
    conn.commit()
    # A ``keep`` batch only ever INSERTS, so one that landed no ``active`` row cannot
    # have changed the RESOLVED dictionary (proposals are never applied to a
    # question) — that is why mining does not invalidate. An upsert may have replaced
    # an active row, so it always does.
    if conflict == CONFLICT_UPSERT or any(r["status"] == "active" for r in landed):
        _invalidate()
    return landed


def create_shorthand(
    conn: Any, tenant_id: str, *, term: str, expansion: str, status: str = "active",
    created_by: str = "", source: str = "admin", note: str = "",
    kind: str = DEFAULT_KIND, source_document_id: int | None = None,
) -> dict[str, Any]:
    """Upsert ONE tenant-scoped row (never the shared dictionary) + invalidate."""
    landed = write_rows(
        conn, tenant_id, [{"term": term, "expansion": expansion, "kind": kind,
                           "note": note}],
        status=status, source=source, created_by=created_by,
        source_document_id=source_document_id)
    return landed[0]


def update_shorthand(
    conn: Any, tenant_id: str, row_id: int, *, status: str | None = None,
    expansion: str | None = None, kind: str | None = None, actor: str = "",
) -> dict[str, Any] | None:
    """Review decision on a TENANT-OWNED row: new ``status``, ``expansion``, ``kind``.

    Returns the updated row, or ``None`` when no own-tenant row matched (absent, or
    shared and therefore read-only here). An ``active`` row needs a non-empty
    expansion — judged on the row as it will be (an empty value on an active row,
    or activating a row whose stored expansion is empty, is a ``ValueError``)."""
    sets: list[str] = []
    params: list[Any] = []
    if expansion is not None:
        sets.append("expansion = %s")
        params.append(expansion.strip())
    if status is not None:
        if status not in STATUSES:
            raise ValueError(f"status phải thuộc {STATUSES}, nhận {status!r}")
        sets.append("status = %s")
        params.append(status)
    if kind is not None:
        if kind not in KINDS:
            raise ValueError(f"kind phải thuộc {KINDS}, nhận {kind!r}")
        sets.append("kind = %s")
        params.append(kind)
    if not sets:
        raise ValueError("cần ít nhất một trong: status, expansion, kind")
    if status == "active" or expansion is not None:  # judge the row as it WILL be
        stored = get_shorthand(conn, tenant_id, row_id) or {}
        final = (status or str(stored.get("status") or ""),
                 expansion if expansion is not None else str(stored.get("expansion") or ""))
        if final[0] == "active" and not final[1].strip():
            raise ValueError("một mục 'active' phải có expansion")
    sets.append("updated_at = NOW()")
    params += [int(row_id), tenant_id]
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE kb_shorthand SET {', '.join(sets)} "
            f"WHERE id = %s AND tenant_id = %s RETURNING {_SELECT}",
            tuple(params),
        )
        row = cur.fetchone()
        if row is not None:
            _audit(cur, tenant_id, actor, AUDIT_REVIEW, {
                "id": int(row["id"]), "term": str(row["term"]),
                "status": row["status"], "kind": row["kind"],
                "expansion_changed": expansion is not None,
            })
    conn.commit()
    if row is None:
        return None
    _invalidate()
    return dict(row)


# ── HITL mining from the refused-question backlog ────────────────────────────


#: Candidate terms in ONE statement, in the corpus' own lexeme space. ``q`` = the
#: questions' lexemes (same expression ``kb_chunk.tsv`` is generated with); ``vocab``
#: = every lexeme of the tenant's READY corpus (known words are not gaps); ``known``
#: = terms already in ``kb_shorthand`` (ANY status: a rejection sticks).
_CANDIDATES_SQL = """
WITH q AS (
    SELECT t.txt, tok
    FROM unnest(%(texts)s::text[]) AS t(txt),
         LATERAL unnest(
             tsvector_to_array(to_tsvector('simple', kb_unaccent(t.txt)))) AS tok
),
vocab AS (
    SELECT DISTINCT unnest(tsvector_to_array(c.tsv)) AS tok
    FROM kb_chunk c
    JOIN kb_document d ON d.id = c.document_id
    JOIN kb_collection col ON col.id = d.collection_id
    WHERE col.tenant_id = %(tenant)s AND d.status = 'ready' AND c.status = 'active'
),
known AS (
    SELECT DISTINCT unnest(
               tsvector_to_array(to_tsvector('simple', kb_unaccent(s.term)))) AS tok
    FROM kb_shorthand s
    WHERE s.tenant_id IS NULL OR s.tenant_id = %(tenant)s
)
SELECT q.tok AS term, count(*) AS hits, min(q.txt) AS example
FROM q
WHERE length(q.tok) BETWEEN %(min_len)s AND %(max_len)s
  AND q.tok ~ '^[a-z]+$'
  AND q.tok <> ALL (%(artefacts)s::text[])
  AND q.tok NOT IN (SELECT tok FROM vocab)
  AND q.tok NOT IN (SELECT tok FROM known)
GROUP BY q.tok
ORDER BY count(*) DESC, q.tok
LIMIT %(limit)s
"""


def candidate_terms(
    conn: Any, tenant_id: str, texts: Sequence[str], *, limit: int = MINE_MAX_PROPOSALS,
) -> list[dict[str, Any]]:
    """``[{term, hits, example}]`` — tokens used in ``texts`` that the corpus does
    not know and the dictionary has never seen. Read-only, deterministic order."""
    cleaned = [t for t in (str(x or "").strip() for x in texts) if t]
    if not cleaned:
        return []
    with conn.cursor() as cur:
        cur.execute(_CANDIDATES_SQL, {
            "texts": cleaned, "tenant": tenant_id, "min_len": MINE_MIN_LEN,
            "max_len": MINE_MAX_LEN, "artefacts": list(MASK_ARTEFACT_TOKENS),
            "limit": max(1, int(limit)),
        })
        return [dict(r) for r in cur.fetchall()]


def mine_proposals(
    conn: Any, tenant_id: str, *, limit: int = MINE_MAX_PROPOSALS,
    lookback: int = MINE_LOOKBACK, created_by: str = "", reasons: Sequence[str] = (),
) -> dict[str, Any]:
    """Record wording gaps from the refused-question backlog as ``proposed`` rows.

    Deterministic, no model: a token employees typed in a question we could NOT
    answer, which the corpus vocabulary does not contain, is a candidate. The
    expansion is left EMPTY — guessing what "ksk" means is exactly the decision a
    human must make (D-4 HITL) — and ``proposed`` keeps it out of the live
    dictionary until someone promotes it.

    Question-filler words are dropped with ``lexical_leg.fts_query_text`` (the same
    list retrieval uses), so "thì", "nào", "sao" never become proposals.

    ``reasons`` restricts WHICH refusals are mined (R-5) and travels back in the
    result, so "0 proposals" cannot hide "read the wrong rows". Returns
    ``{scanned, candidates, proposed: [{id, term, hits, example}], reasons}`` with
    ``proposed`` in FREQUENCY order (``candidate_terms``' ``count(*) DESC``).
    """
    from services.runtime.knowledge.lexical_leg import fts_query_text

    from .kb_synonym_mining import unanswered_questions

    questions = unanswered_questions(conn, tenant_id, lookback, reasons)
    candidates = candidate_terms(
        conn, tenant_id, [fts_query_text(q) for q in questions], limit=limit)
    hits = {str(c["term"]): c for c in candidates}
    landed = write_rows(
        conn, tenant_id,
        [{"term": c["term"], "expansion": "",
          "note": str(c["example"] or "")[:NOTE_CHARS]} for c in candidates],
        status="proposed", source="mined", created_by=created_by,
        kind=KIND_ABBREVIATION, conflict=CONFLICT_KEEP)
    proposed = [{"id": int(r["id"]), "term": str(r["term"]),
                 "hits": int(hits[r["term"]]["hits"]), "example": str(r["note"] or "")}
                for r in landed]
    logger.info("kb_shorthand mining tenant=%s reasons=%s scanned=%d candidates=%d "
                "proposed=%d", tenant_id, list(reasons) or "*", len(questions),
                len(candidates), len(proposed))
    return {"scanned": len(questions), "candidates": len(candidates),
            "proposed": proposed, "reasons": list(reasons)}


__all__ = [
    "AUDIT_MAX_TERMS", "AUDIT_REVIEW", "AUDIT_WRITE", "CONFLICTS", "CONFLICT_KEEP", "CONFLICT_UPSERT", "DEFAULT_KIND", "KINDS",
    "KIND_ABBREVIATION", "KIND_SYNONYM", "LIST_LIMIT", "MASK_ARTEFACT_TOKENS",
    "MAX_LIST_LIMIT", "MINE_LOOKBACK", "MINE_MAX_PROPOSALS", "MINE_MAX_LEN",
    "MINE_MIN_LEN", "NOTE_CHARS", "SOURCES", "STATUSES", "active_rows",
    "candidate_terms", "connection", "create_shorthand", "get_shorthand",
    "list_shorthand", "mine_proposals", "terms_for", "update_shorthand",
    "write_rows",
]
