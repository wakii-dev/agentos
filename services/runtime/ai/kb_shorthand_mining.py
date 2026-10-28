"""R-46 / D-4 — "Tìm từ mới": wording gaps mined from the refused-question backlog.

Deterministic, no model: a token employees typed in a question the assistant could NOT
answer, which the tenant's corpus vocabulary does not contain and the dictionary has
never seen (any status — a rejection sticks), becomes a ``proposed`` abbreviation with
an EMPTY expansion. A human fills the meaning in before approving it (422
``EXPANSION_REQUIRED`` otherwise; ``kb_shorthand_active_expansion_chk`` is the last net).

Split out of :mod:`kb_shorthand_store` (500-LOC budget) — NOT a second door: the one
write goes through ``kb_shorthand_store.propose_rows`` (proposals only, never over an
existing row, never over a shared entry).
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

logger = logging.getLogger("agentos.runtime.ai.kb_shorthand_mining")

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

    from . import kb_shorthand_store as store
    from .kb_synonym_mining import unanswered_questions

    questions = unanswered_questions(conn, tenant_id, lookback, reasons)
    candidates = candidate_terms(
        conn, tenant_id, [fts_query_text(q) for q in questions], limit=limit)
    hits = {str(c["term"]): c for c in candidates}
    landed = store.propose_rows(
        conn, tenant_id,
        [{"term": c["term"], "expansion": "",
          "note": str(c["example"] or "")[:store.NOTE_CHARS]} for c in candidates],
        source="mined", created_by=created_by, kind=store.KIND_ABBREVIATION)
    proposed = [{"id": int(r["id"]), "term": str(r["term"]),
                 "hits": int(hits[r["term"]]["hits"]), "example": str(r["note"] or "")}
                for r in landed]
    logger.info("kb_shorthand mining tenant=%s reasons=%s scanned=%d candidates=%d "
                "proposed=%d", tenant_id, list(reasons) or "*", len(questions),
                len(candidates), len(proposed))
    return {"scanned": len(questions), "candidates": len(candidates),
            "proposed": proposed, "reasons": list(reasons)}


__all__ = ["MASK_ARTEFACT_TOKENS", "MINE_LOOKBACK", "MINE_MAX_LEN", "MINE_MAX_PROPOSALS",
           "MINE_MIN_LEN", "candidate_terms", "mine_proposals"]
