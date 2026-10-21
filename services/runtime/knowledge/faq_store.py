"""SQL writers/readers for derived FAQ rows (spec T-17, T-21; ADR-0055).

Split out of :mod:`services.runtime.knowledge.faq_gate` for the 500-LOC budget, and
because the **API edit screen** (``services/api/_kb_faq_db.py``) needs the same
writers: a human edit and an automatic publish must produce the same row shape, the
same revision history and the same journal entry, or the two paths would drift.

Invariants enforced here rather than left to callers:

* an FAQ row **always** inherits the source document's applicability scopes
  (``kb_applicability`` subject_kind ``faq``) — ``kb_answer_router.find_faq``
  filters on them, so an FAQ without them is unservable (fail-closed, R-17);
* every mutation appends to ``kb_faq_revision`` (never overwrites history) and to
  ``kb_gate_log`` (the only oversight surface — there is no approval queue);
* only a row that is ``published`` AND carries an embedding can ever be served, so
  ``rejected`` rows are written WITHOUT an embedding as a second lock.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Sequence

logger = logging.getLogger(__name__)

#: Question-identity key for dedupe + conflict detection: whitespace-collapsed,
#: case-folded, trailing punctuation dropped. Deliberately NOT semantic — two
#: differently-worded questions are different keys and are resolved by the
#: conflict rule on the ANSWER, not by a similarity guess.
_WS = re.compile(r"\s+")
_TRAIL = " \t?!.:;,"

_LIST_SQL = """
    SELECT f.id, f.question, f.answer, f.answer_spans, f.paraphrases, f.section_path,
           f.source_document_id, f.section_id, f.origin, f.status, f.needs_review,
           f.needs_review_reason, f.effective_from, f.effective_to, f.published_by,
           f.published_at, f.reject_reason, f.retract_reason, f.revision,
           f.source_content_hash, f.edited_by, f.edited_at, f.created_at, f.updated_at,
           (f.embedding IS NOT NULL) AS has_embedding,
           d.doc_code, d.title AS document_title, d.status AS document_status,
           (SELECT array_agg(ap.scope_id ORDER BY ap.scope_id) FROM kb_applicability ap
             WHERE ap.subject_kind = 'faq' AND ap.subject_id = f.id) AS scope_ids,
           (SELECT count(*) FROM kb_faq_feedback fb
             WHERE fb.faq_id = f.id AND NOT fb.helpful) AS unhelpful_total
    FROM kb_faq f
    LEFT JOIN kb_document d ON d.id = f.source_document_id
    WHERE f.tenant_id = %(tenant)s
"""


def question_key(question: str) -> str:
    """Normalised identity of a question (dedupe + conflict key)."""
    return _WS.sub(" ", str(question or "").strip()).casefold().strip(_TRAIL)


def _spans_json(spans: Sequence[str]) -> str:
    return json.dumps([str(s) for s in spans], ensure_ascii=False)


def answer_from_spans(spans: Sequence[str]) -> str:
    """The DISPLAYED answer of a generated FAQ: the verified extracts, joined.

    Mirrors ``kb_answer_router._answer_text`` so what the gate proves is exactly
    what a user is shown — no model prose can enter between the two (R-24 §1)."""
    return "\n".join(str(s).strip() for s in spans if str(s).strip())


def embed_question(question: str) -> list[float] | None:
    """Embed an FAQ question for T1 kNN, or ``None`` if the provider fails.

    ``kind='query'`` — NOT ``passage``. The router embeds the user's question with
    the e5 ``query:`` prefix and compares it against this vector, so both sides of
    the comparison must carry the same prefix (symmetric question↔question match).
    Embedding ``passage:`` here would systematically depress every T1 score.

    A provider failure returns ``None`` instead of raising: the row is still worth
    persisting (admin-visible, editable) and simply cannot be served until it is
    re-embedded — far better than discarding a gate-approved extraction.
    """
    from .ingest import _embed_text

    try:
        return _embed_text(question, kind="query")
    except (RuntimeError, ValueError, OSError) as exc:
        logger.warning("kb_faq: embedding failed for a question (%s) — row stays "
                       "unservable until re-embedded", type(exc).__name__)
        return None


def _vector_literal(vector: Sequence[float] | None) -> str | None:
    if vector is None:
        return None
    return "[" + ",".join(str(float(v)) for v in vector) + "]"


def log_gate(
    conn: Any, tenant_id: str, *, subject_kind: str, decision: str,
    subject_id: int | None = None, document_id: int | None = None,
    section_path: str = "", reason_code: str = "", detail: str = "",
    gate_version: str = "", actor: str = "", approval_stage_id: int | None = None,
    actor_role: str = "",
) -> int:
    """Append one row to the publish-gate journal (``kb_gate_log``).

    ``approval_stage_id`` + ``actor_role`` are what make the journal answer R-19's
    question — *which step, which role, which person, when* — for a chain decision. They
    stay OPTIONAL because the automatic gate's own decisions (reject / retract on a
    source change) belong to no stage and no human role; writing a stage there would be
    a lie. The column carries no FK on purpose (the journal is append-only and must stay
    readable whatever happens to the configuration it names).
    """
    from . import metrics as _m

    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_gate_log (tenant_id, subject_kind, subject_id, document_id, "
            "    section_path, decision, reason_code, detail, gate_version, actor, "
            "    approval_stage_id, actor_role) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (tenant_id, subject_kind, subject_id, document_id, section_path[:500],
             decision, reason_code[:64], detail[:1000], gate_version[:32], actor[:120],
             approval_stage_id, actor_role[:64]),
        )
        row_id = int(cur.fetchone()["id"])
    _m.record_gate_decision(subject_kind, decision, reason_code)
    return row_id


def add_revision(conn: Any, tenant_id: str, faq_id: int, *, note: str,
                 edited_by: str = "") -> int:
    """Snapshot the CURRENT ``kb_faq`` row into ``kb_faq_revision`` (append-only)."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_faq_revision (faq_id, tenant_id, revision, question, answer, "
            "    answer_spans, paraphrases, origin, status, effective_from, effective_to, "
            "    edited_by, note) "
            "SELECT f.id, f.tenant_id, f.revision, f.question, f.answer, f.answer_spans, "
            "       f.paraphrases, f.origin, f.status, f.effective_from, f.effective_to, "
            "       %(by)s, %(note)s "
            "FROM kb_faq f WHERE f.id = %(faq)s AND f.tenant_id = %(tenant)s "
            "ON CONFLICT (faq_id, revision) DO UPDATE SET note = EXCLUDED.note "
            "RETURNING id",
            {"faq": int(faq_id), "tenant": tenant_id, "by": edited_by[:120],
             "note": note[:500]},
        )
        row = cur.fetchone()
    return int(row["id"]) if row else 0


def write_applicability(conn: Any, tenant_id: str, faq_id: int,
                        scope_ids: Sequence[int], *, subject_kind: str = "faq") -> int:
    """Replace a derived row's applicability with ``scope_ids`` (inherited, R-17)."""
    if subject_kind not in ("faq", "fact"):
        raise ValueError(f"subject_kind không hợp lệ: {subject_kind!r}")
    wanted = sorted({int(s) for s in scope_ids or []})
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM kb_applicability WHERE subject_kind = %s AND subject_id = %s "
            "AND tenant_id = %s AND NOT (scope_id = ANY(%s::bigint[]))",
            (subject_kind, int(faq_id), tenant_id, wanted or [0]),
        )
        for scope_id in wanted:
            cur.execute(
                "INSERT INTO kb_applicability (subject_kind, subject_id, scope_id, tenant_id) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (subject_kind, int(faq_id), scope_id, tenant_id),
            )
    return len(wanted)


def find_existing(conn: Any, tenant_id: str, *, question: str,
                  section_id: int | None, document_id: int | None) -> dict[str, Any] | None:
    """The FAQ row this proposal is a repeat of, if any (dedupe probe).

    Identity is ``question_key`` + source section (falling back to the document when
    the row predates section linkage). Scoped to non-archived rows so a previously
    archived wording does not block a fresh publish.
    """
    with conn.cursor() as cur:
        cur.execute(
            _LIST_SQL + " AND f.status <> 'archived'"
            "   AND regexp_replace(btrim(lower(f.question)), '[?!.:;, \\t]+$', '') = %(key)s"
            "   AND (%(section)s::bigint IS NULL OR f.section_id = %(section)s::bigint)"
            "   AND (%(doc)s::bigint IS NULL OR f.source_document_id = %(doc)s::bigint)"
            " ORDER BY f.id LIMIT 1",
            {"tenant": tenant_id, "key": question_key(question),
             "section": int(section_id) if section_id else None,
             "doc": int(document_id) if document_id else None},
        )
        row = cur.fetchone()
    return dict(row) if row else None


def published_rivals(conn: Any, tenant_id: str, *, question: str,
                     scope_ids: Sequence[int], exclude_id: int | None = None) -> list[dict[str, Any]]:
    """Published FAQ rows answering the SAME question in an overlapping scope.

    The input of gate condition 4 (R-24/R-25). Scope overlap — not equality — is the
    test: one shared applicability scope is enough for a user to receive both
    answers for the same question, which is exactly the contradiction to block.
    """
    scopes = sorted({int(s) for s in scope_ids or []})
    if not scopes:
        return []
    with conn.cursor() as cur:
        cur.execute(
            _LIST_SQL + " AND f.status = 'published'"
            "   AND regexp_replace(btrim(lower(f.question)), '[?!.:;, \\t]+$', '') = %(key)s"
            "   AND (%(exclude)s::bigint IS NULL OR f.id <> %(exclude)s::bigint)"
            "   AND EXISTS (SELECT 1 FROM kb_applicability ap"
            "               WHERE ap.subject_kind = 'faq' AND ap.subject_id = f.id"
            "                 AND ap.scope_id = ANY(%(scopes)s::bigint[]))"
            " ORDER BY f.id",
            {"tenant": tenant_id, "key": question_key(question), "scopes": scopes,
             "exclude": int(exclude_id) if exclude_id else None},
        )
        return [dict(r) for r in cur.fetchall()]


def insert_faq(
    conn: Any, tenant_id: str, *, question: str, answer: str, answer_spans: Sequence[str],
    paraphrases: Sequence[str] = (), document_id: int | None = None,
    section_id: int | None = None, section_path: str = "", origin: str = "generated",
    status: str = "candidate", effective_from: Any = None, effective_to: Any = None,
    published_by: str | None = None, reject_reason: str | None = None,
    source_content_hash: str | None = None, embedding: Sequence[float] | None = None,
    edited_by: str | None = None, needs_review: bool = False,
    needs_review_reason: str | None = None,
) -> int:
    """Insert one ``kb_faq`` row; returns its id. Caller commits.

    ``needs_review`` lets a row be published ALREADY pulled from T1 (the router
    filters ``NOT needs_review``) — used when the answer is verbatim-correct but its
    wording may not be served as-is, e.g. a banned pronoun survives cleaning (G3).
    """
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_faq (tenant_id, question, answer, answer_spans, paraphrases, "
            "    source_document_id, section_id, section_path, origin, status, "
            "    effective_from, effective_to, published_by, published_at, reject_reason, "
            "    source_content_hash, embedding, edited_by, edited_at, needs_review, "
            "    needs_review_reason) "
            "VALUES (%(tenant)s, %(q)s, %(a)s, %(spans)s, %(para)s, %(doc)s, %(section)s, "
            "    %(path)s, %(origin)s, %(status)s, %(eff_from)s, %(eff_to)s, %(pub_by)s, "
            "    CASE WHEN %(status)s = 'published' THEN NOW() ELSE NULL END, %(reject)s, "
            "    %(hash)s, %(vec)s::vector, %(by)s::text, "
            "    CASE WHEN %(by)s::text IS NULL THEN NULL ELSE NOW() END, %(review)s, "
            "    %(review_reason)s) "
            "RETURNING id",
            {"tenant": tenant_id, "q": question[:4000], "a": answer,
             "spans": _spans_json(answer_spans), "para": _spans_json(paraphrases),
             "doc": document_id, "section": section_id, "path": section_path[:500],
             "origin": origin, "status": status, "eff_from": effective_from,
             "eff_to": effective_to, "pub_by": published_by, "reject": reject_reason,
             "hash": source_content_hash, "vec": _vector_literal(embedding),
             "by": edited_by, "review": bool(needs_review),
             "review_reason": needs_review_reason},
        )
        return int(cur.fetchone()["id"])


def update_faq(conn: Any, tenant_id: str, faq_id: int, **fields: Any) -> bool:
    """Patch an existing ``kb_faq`` row with the given columns only.

    ``answer_spans`` / ``paraphrases`` are JSON-encoded, ``embedding`` is cast to
    ``vector``, ``revision`` is bumped by the caller via ``bump_revision=True``.
    Unknown column names raise — never silently ignored."""
    allowed = {
        "question", "answer", "answer_spans", "paraphrases", "origin", "status",
        "effective_from", "effective_to", "published_by", "reject_reason",
        "retract_reason", "needs_review", "needs_review_reason", "source_content_hash",
        "section_id", "section_path", "embedding", "edited_by",
    }
    bump = bool(fields.pop("bump_revision", False))
    touch_edited = bool(fields.pop("touch_edited_at", False))
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"update_faq: cột không hợp lệ {sorted(unknown)}")
    sets: list[str] = ["updated_at = NOW()"]
    params: dict[str, Any] = {"faq": int(faq_id), "tenant": tenant_id}
    for key, value in fields.items():
        if key in ("answer_spans", "paraphrases"):
            params[key] = _spans_json(value or [])
            sets.append(f"{key} = %({key})s")
        elif key == "embedding":
            params[key] = _vector_literal(value)
            sets.append(f"{key} = %({key})s::vector")
        else:
            params[key] = value
            sets.append(f"{key} = %({key})s")
    if fields.get("status") == "published":
        sets.append("published_at = NOW()")
    if bump:
        sets.append("revision = revision + 1")
    if touch_edited:
        sets.append("edited_at = NOW()")
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE kb_faq SET {', '.join(sets)} "
            "WHERE id = %(faq)s AND tenant_id = %(tenant)s RETURNING id", params)
        return cur.fetchone() is not None


def get_faq(conn: Any, tenant_id: str, faq_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(_LIST_SQL + " AND f.id = %(faq)s",
                    {"tenant": tenant_id, "faq": int(faq_id)})
        row = cur.fetchone()
    return dict(row) if row else None


def list_faq(
    conn: Any, tenant_id: str, *, status: str | None = None, origin: str | None = None,
    needs_review: bool | None = None, document_id: int | None = None,
    search: str | None = None, limit: int = 100,
) -> list[dict[str, Any]]:
    """Admin listing with optional filters (all parameterized)."""
    sql = _LIST_SQL + (
        "   AND (%(status)s::text IS NULL OR f.status = %(status)s)"
        "   AND (%(origin)s::text IS NULL OR f.origin = %(origin)s)"
        "   AND (%(review)s::boolean IS NULL OR f.needs_review = %(review)s)"
        "   AND (%(doc)s::bigint IS NULL OR f.source_document_id = %(doc)s::bigint)"
        "   AND (%(q)s::text IS NULL OR f.question ILIKE %(q)s OR f.answer ILIKE %(q)s)"
        " ORDER BY f.updated_at DESC, f.id DESC LIMIT %(limit)s"
    )
    with conn.cursor() as cur:
        cur.execute(sql, {
            "tenant": tenant_id, "status": status or None, "origin": origin or None,
            "review": needs_review, "doc": int(document_id) if document_id else None,
            "q": f"%{search.strip()}%" if (search or "").strip() else None,
            "limit": max(1, min(int(limit), 500)),
        })
        return [dict(r) for r in cur.fetchall()]


def list_revisions(conn: Any, tenant_id: str, faq_id: int, *, limit: int = 50) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, revision, question, answer, origin, status, edited_by, note, "
            "       created_at FROM kb_faq_revision "
            "WHERE tenant_id = %s AND faq_id = %s ORDER BY revision DESC, id DESC LIMIT %s",
            (tenant_id, int(faq_id), max(1, min(int(limit), 200))))
        return [dict(r) for r in cur.fetchall()]


def list_gate_log(conn: Any, tenant_id: str, *, decision: str | None = None,
                  limit: int = 100) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, subject_kind, subject_id, document_id, section_path, decision, "
            "       reason_code, detail, gate_version, actor, created_at FROM kb_gate_log "
            "WHERE tenant_id = %(tenant)s "
            "  AND (%(decision)s::text IS NULL OR decision = %(decision)s) "
            "ORDER BY created_at DESC, id DESC LIMIT %(limit)s",
            {"tenant": tenant_id, "decision": decision or None,
             "limit": max(1, min(int(limit), 500))})
        return [dict(r) for r in cur.fetchall()]


def list_conflicts(conn: Any, tenant_id: str, *, include_resolved: bool = False,
                   limit: int = 100) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.id, c.kind, c.attribute, c.subject_a, c.subject_b, c.detail, "
            "       c.status, c.scope_id, s.label AS scope_label, c.resolved_by, "
            "       c.resolved_at, c.created_at "
            "FROM kb_conflict c LEFT JOIN kb_scope s ON s.id = c.scope_id "
            "WHERE c.tenant_id = %(tenant)s "
            "  AND (%(all)s OR c.status = 'open') "
            "ORDER BY c.created_at DESC, c.id DESC LIMIT %(limit)s",
            {"tenant": tenant_id, "all": bool(include_resolved),
             "limit": max(1, min(int(limit), 500))})
        return [dict(r) for r in cur.fetchall()]


def resolve_conflict(conn: Any, tenant_id: str, conflict_id: int, *, actor: str) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_conflict SET status = 'resolved', resolved_by = %s, "
            "resolved_at = NOW() WHERE id = %s AND tenant_id = %s AND status = 'open' "
            "RETURNING id", (actor[:120], int(conflict_id), tenant_id))
        return cur.fetchone() is not None


__all__ = [
    "add_revision", "answer_from_spans", "embed_question", "find_existing", "get_faq",
    "insert_faq", "list_conflicts", "list_faq", "list_gate_log", "list_revisions",
    "log_gate", "published_rivals", "question_key", "resolve_conflict", "update_faq",
    "write_applicability",
]
