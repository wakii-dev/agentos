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

from .soft_wrap import unwrap

logger = logging.getLogger(__name__)

#: The row vocabularies come from the migration that OWNS the CHECK constraints
#: (``migrations.kb_feedback_wave``), never from a second list here: a store that
#: spells a status differently from its CHECK is a silent-wrong writer (the DB
#: would reject it) or a silent-wrong reader (it would filter nothing).
from services.runtime.migrations.kb_feedback_wave import (  # noqa: E402
    FAQ_GATE_DECISIONS, FAQ_STATUSES,
)
from services.runtime.ai.kb_citation_compact import with_section_label  # noqa: E402
# ``kb_conflict`` readers: split for the 500-LOC budget (§6.2), re-exported so that
# ``faq_store.*`` stays their one import surface.
from .faq_conflict_store import list_conflicts, resolve_conflict  # noqa: E402,F401
from .kb_lifecycle_sql import UPSERT_APPLICABILITY  # noqa: E402
# R-6 review states + the per-caller button authority: split for the 500-LOC budget
# (§6.2), re-exported so ``faq_store.STATUS_*`` / ``REQUEST_CHANGES_FROM`` /
# ``FAQ_ACTIONS`` / ``allowed_actions`` stay the one import surface (used by
# ``faq_approval``, ``routes_kb_faq`` and the tests).
from .faq_actions import (  # noqa: E402,F401
    FAQ_ACTIONS, REQUEST_CHANGES_FROM, STATUS_CANDIDATE, STATUS_CHANGES_REQUESTED,
    STATUS_PUBLISHED, allowed_actions,
)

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
           f.published_at, f.reject_reason, f.retract_reason, f.review_note, f.revision,
           f.source_content_hash, f.edited_by, f.edited_at, f.created_at, f.updated_at,
           f.approval_stage_id, f.section_ord, f.source_unanswered_id,
           f.near_dup_of, f.near_dup_score, f.needs_dup_review,
           (SELECT q.question FROM kb_faq q WHERE q.id = f.near_dup_of) AS near_dup_question,
           (f.embedding IS NOT NULL) AS has_embedding,
           d.doc_code, d.title AS document_title, d.status AS document_status,
           d.category_id, cat.slug AS category_slug, cat.label AS category_label,
           (SELECT array_agg(ap.scope_id ORDER BY ap.scope_id) FROM kb_applicability ap
             WHERE ap.status = 'active' AND ap.subject_kind = 'faq' AND ap.subject_id = f.id) AS scope_ids,
           (SELECT count(*) FROM kb_faq_feedback fb
             WHERE fb.faq_id = f.id AND NOT fb.helpful) AS unhelpful_total
    FROM kb_faq f
    LEFT JOIN kb_document d ON d.id = f.source_document_id
    LEFT JOIN kb_category cat ON cat.id = d.category_id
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
    what a user is shown — no model prose can enter between the two (R-24 §1).
    PDF soft line breaks inside a span read as one sentence (``soft_wrap.unwrap``, #3051)."""
    return "\n".join(unwrap(str(s).strip()) for s in spans if str(s).strip())


def embed_question(question: str) -> list[float] | None:
    """Embed an FAQ question — or a way of asking (``faq_derived``, which shares this
    function) — for T1 kNN; ``None`` when the provider fails.

    ``kind='query'`` — NOT ``passage``. The router embeds the employee's question with
    the e5 ``query:`` prefix and compares it against this vector, so both sides must
    carry the same prefix (symmetric question↔question match); ``passage:`` would
    systematically depress every T1 score. A provider failure returns ``None`` instead
    of raising: the row is still worth persisting (admin-visible, editable) and simply
    cannot be served until it is re-embedded — far better than discarding a
    gate-approved extraction."""
    from .ingest import _embed_text

    try:
        return _embed_text(question, kind="query")
    except (RuntimeError, ValueError, OSError) as exc:
        logger.warning("kb_faq: embedding failed for a question (%s) — row stays "
                       "unservable until re-embedded", type(exc).__name__)
        return None


#: A change to one of these makes an FAQ's derived rows stale (R-5 + R-11); a status
#: flip or a ``needs_review`` write must NOT re-run them.
_DERIVED_INPUTS = frozenset({"question", "paraphrases", "embedding"})


def _sync_derived(conn: Any, tenant_id: str, faq_id: int) -> None:
    """Re-derive the row's ways of asking + near-duplicate flag (R-5, R-11) — hooked
    into the two writers below, the ONE door every FAQ path uses (see ``faq_derived``
    for why it is not threaded through the six callers)."""
    from . import faq_derived

    faq_derived.sync(conn, tenant_id, int(faq_id))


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
            cur.execute(UPSERT_APPLICABILITY, (subject_kind, int(faq_id), scope_id, tenant_id))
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
            "               WHERE ap.status = 'active' AND ap.subject_kind = 'faq' AND ap.subject_id = f.id"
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
    needs_review_reason: str | None = None, approval_stage_id: int | None = None,
    section_ord: int | None = None, source_unanswered_id: int | None = None,
) -> int:
    """Insert one ``kb_faq`` row; returns its id. Caller commits.

    ``needs_review`` lets a row be published ALREADY pulled from T1 (the router
    filters ``NOT needs_review``) — used when the answer is verbatim-correct but its
    wording may not be served as-is, e.g. a banned pronoun survives cleaning (G3).

    ``approval_stage_id`` is the stage the row WAITS ON (R-19; ``None`` = outside the
    chain), ``section_ord`` is the DURABLE half of the FAQ↔section binding (R-23:
    ``kb_section.id`` is re-created by every ingest, ``(document_id, ord)`` is not), and
    ``source_unanswered_id`` is the backlog question it answers (R-26b).
    """
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_faq (tenant_id, question, answer, answer_spans, paraphrases, "
            "    source_document_id, section_id, section_path, origin, status, "
            "    effective_from, effective_to, published_by, published_at, reject_reason, "
            "    source_content_hash, embedding, edited_by, edited_at, needs_review, "
            "    needs_review_reason, approval_stage_id, section_ord, source_unanswered_id) "
            "VALUES (%(tenant)s, %(q)s, %(a)s, %(spans)s, %(para)s, %(doc)s, %(section)s, "
            "    %(path)s, %(origin)s, %(status)s, %(eff_from)s, %(eff_to)s, %(pub_by)s, "
            "    CASE WHEN %(status)s = 'published' THEN NOW() ELSE NULL END, %(reject)s, "
            "    %(hash)s, %(vec)s::vector, %(by)s::text, "
            "    CASE WHEN %(by)s::text IS NULL THEN NULL ELSE NOW() END, %(review)s, "
            "    %(review_reason)s, %(stage)s, %(ord)s, %(unanswered)s) "
            "RETURNING id",
            {"tenant": tenant_id, "q": question[:4000], "a": answer,
             "spans": _spans_json(answer_spans), "para": _spans_json(paraphrases),
             "doc": document_id, "section": section_id, "path": section_path[:500],
             "origin": origin, "status": status, "eff_from": effective_from,
             "eff_to": effective_to, "pub_by": published_by, "reject": reject_reason,
             "hash": source_content_hash, "vec": _vector_literal(embedding),
             "by": edited_by, "review": bool(needs_review),
             "review_reason": needs_review_reason, "stage": approval_stage_id,
             "ord": section_ord, "unanswered": source_unanswered_id},
        )
        faq_id = int(cur.fetchone()["id"])
    _sync_derived(conn, tenant_id, faq_id)
    return faq_id


def update_faq(conn: Any, tenant_id: str, faq_id: int, **fields: Any) -> bool:
    """Patch an existing ``kb_faq`` row with the given columns only.

    ``answer_spans`` / ``paraphrases`` are JSON-encoded, ``embedding`` is cast to
    ``vector``, ``revision`` is bumped by the caller via ``bump_revision=True``.
    Unknown column names raise — never silently ignored."""
    allowed = {
        "question", "answer", "answer_spans", "paraphrases", "origin", "status",
        "effective_from", "effective_to", "published_by", "reject_reason",
        "retract_reason", "review_note", "needs_review", "needs_review_reason",
        "source_content_hash", "section_id", "section_path", "embedding", "edited_by",
        "approval_stage_id", "section_ord", "source_unanswered_id",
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
        updated = cur.fetchone() is not None
    if updated and not _DERIVED_INPUTS.isdisjoint(fields):
        _sync_derived(conn, tenant_id, faq_id)
    return updated


def get_faq(conn: Any, tenant_id: str, faq_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(_LIST_SQL + " AND f.id = %(faq)s",
                    {"tenant": tenant_id, "faq": int(faq_id)})
        row = cur.fetchone()
    return with_section_label(row) if row else None


def status_after_edit(current_status: str, *, pending: bool = False) -> str:
    """The status a HUMAN edit lands the row in (R-6 + R-19) — the single rule for it.

    ``pending=True`` (the row is waiting at an approval stage) ⇒ ``candidate``: an edit
    inside the chain is authoring, never a release, so the row keeps waiting on its stage
    and the stage's approve is still the only way to T1.

    Outside the chain the historical rule holds: an FAQ the reviewer sent back
    (``changes_requested``) returns to the review queue (``candidate``) when edited,
    while any other row keeps publishing on save (ADR-0055 §6b: there is no separate
    approval queue, the gate + the editor's accountability is it).
    """
    if pending:
        return STATUS_CANDIDATE
    return (STATUS_CANDIDATE if str(current_status or "") == STATUS_CHANGES_REQUESTED
            else STATUS_PUBLISHED)


#: Every row action the admin FAQ table can offer, and the pure
#: :func:`allowed_actions` verdict for a (row, caller) pair, both live in
#: :mod:`faq_actions` (split for the 500-LOC budget) and are re-exported above.


def list_faq(
    conn: Any, tenant_id: str, *, status: str | None = None, origin: str | None = None,
    needs_review: bool | None = None, document_id: int | None = None,
    category_id: int | None = None, search: str | None = None, limit: int = 100,
    approval_stage_ids: Sequence[int] = (), pending: bool | None = None,
    needs_dup_review: bool | None = None, departments: Sequence[str] | None = None,
    statuses: Sequence[str] | None = None, offset: int = 0,
) -> list[dict[str, Any]]:
    """Admin listing, filters parameterized; ``departments`` (R-4) filters before LIMIT.
    ``statuses`` (any of) + ``offset`` page through the rows of a ``review_state`` filter
    (#3102, ``faq_review_state.statuses_for``).
    A row whose department is unknown is READ by every department (OQ-15) but is never
    WORK: the queue read (``pending=True``) leaves it out, like the badge
    (``department_access.pending_counts``) — nobody may act on it (R-25 / D-17).

    ``category_id`` filters on the SOURCE DOCUMENT's category (R-12/AD-10: an FAQ has
    no category column of its own — it inherits the one of the document it cites), so
    the filter and the projected ``category_id`` can never disagree.

    ``approval_stage_ids`` (a step's id + its alias ids) + ``pending`` are the queue read
    (R-19): "what is waiting at this step", which is why no second query exists for the
    queue. ``pending=True`` means ``status ∈ (candidate, changes_requested)`` — the two
    states that mean "a stage still has to act".
    ``needs_dup_review=True`` is HR's near-duplicate worklist (R-11).

    ``search`` is ONE box (R-25): a bare integer looks the row up BY ID as well as by
    text, so the admin can paste an FAQ id straight in — there is deliberately no
    ``?id=`` parameter and no ``/kb/faq/search`` route to become a second read path.
    The id branch is an extra ``OR`` on the SAME predicate, so every existing caller
    keeps its behaviour and a numeric question like "12" still matches its text too."""
    raw = (search or "").strip()
    search_id = int(raw) if raw.isdigit() and len(raw) <= 18 else None
    sql = _LIST_SQL + (
        "   AND (%(status)s::text IS NULL OR f.status = %(status)s)"
        "   AND (%(statuses)s::text[] IS NULL OR f.status = ANY(%(statuses)s::text[]))"
        "   AND (%(origin)s::text IS NULL OR f.origin = %(origin)s)"
        "   AND (%(review)s::boolean IS NULL OR f.needs_review = %(review)s)"
        "   AND (%(dup)s::boolean IS NULL OR f.needs_dup_review = %(dup)s)"
        "   AND (%(doc)s::bigint IS NULL OR f.source_document_id = %(doc)s::bigint)"
        "   AND (%(category)s::bigint IS NULL OR d.category_id = %(category)s::bigint)"
        "   AND (%(stage)s::bigint[] IS NULL OR f.approval_stage_id = ANY(%(stage)s::bigint[]))"
        "   AND (%(pending)s::boolean IS NULL"
        "        OR (f.status = ANY(%(pending_statuses)s::text[])) = %(pending)s::boolean)"
        "   AND (%(depts)s::text[] IS NULL OR cat.owner_department_slug = ANY(%(depts)s::text[])"
        "        OR (coalesce(cat.owner_department_slug, '') = ''"
        "            AND %(pending)s::boolean IS NOT TRUE))"
        "   AND (%(q)s::text IS NULL OR f.question ILIKE %(q)s OR f.answer ILIKE %(q)s"
        "        OR (%(q_id)s::bigint IS NOT NULL AND f.id = %(q_id)s::bigint))"
        " ORDER BY f.updated_at DESC, f.id DESC LIMIT %(limit)s OFFSET %(offset)s"
    )
    with conn.cursor() as cur:
        cur.execute(sql, {
            "tenant": tenant_id, "status": status or None, "origin": origin or None,
            "review": needs_review, "doc": int(document_id) if document_id else None,
            "category": int(category_id) if category_id else None,
            "stage": [int(i) for i in approval_stage_ids] or None,
            "pending": pending, "dup": needs_dup_review,
            "depts": None if departments is None else sorted(departments),
            "pending_statuses": [STATUS_CANDIDATE, STATUS_CHANGES_REQUESTED],
            "q": f"%{raw}%" if raw else None, "q_id": search_id,
            "limit": max(1, min(int(limit), 500)), "offset": max(0, int(offset)),
            "statuses": None if statuses is None else list(statuses),
        })
        return [with_section_label(r) for r in cur.fetchall()]


def rebind_sections(conn: Any, tenant_id: str, document_id: int) -> int:
    """Re-resolve ``kb_faq.section_id`` after a re-ingest; returns the rows re-bound.

    ``kb_section.id`` does not survive an ingest (``doc_ingest.clear_partial`` DELETEs
    the rows, ``write_sections`` re-INSERTs fresh ``BIGSERIAL`` ids) and the FK is
    ``ON DELETE SET NULL``, so the pointer degrades instead of failing and something
    has to put it back. That something is :mod:`faq_rebind` — ONE binding rule for
    every caller — which re-finds each row's gate-verified ``answer_spans`` in the NEW
    sections and flags what it cannot prove. ``(document_id, ord)`` alone is NOT the
    key any more: R-9 changes the section layout, so an ord that still exists can
    address a different section, and an UPDATE by ord would re-bind onto it silently.

    Idempotent (only rows whose pointer is NULL), tenant-scoped, caller commits.
    """
    from . import faq_rebind

    return int(faq_rebind.rebind(conn, int(document_id),
                                 tenant_id=tenant_id)["rebound"])


def list_revisions(conn: Any, tenant_id: str, faq_id: int, *, limit: int = 50) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, revision, question, answer, origin, status, edited_by, note, "
            "       created_at FROM kb_faq_revision "
            "WHERE tenant_id = %s AND faq_id = %s ORDER BY revision DESC, id DESC LIMIT %s",
            (tenant_id, int(faq_id), max(1, min(int(limit), 200))))
        return [dict(r) for r in cur.fetchall()]


def list_gate_log(conn: Any, tenant_id: str, **kwargs: Any) -> list[dict[str, Any]]:
    """The gate journal (R-19 role + stage, R-37 department scope, R-52 ``origin``) — ONE
    read, :func:`gate_log_read.list_gate_log`. Imported lazily: ``department_access``
    (which the read scope builds on) imports this module."""
    from .gate_log_read import list_gate_log as _read

    return _read(conn, tenant_id, **kwargs)


__all__ = [
    "FAQ_ACTIONS", "FAQ_GATE_DECISIONS", "FAQ_STATUSES", "REQUEST_CHANGES_FROM",
    "STATUS_CANDIDATE", "STATUS_CHANGES_REQUESTED", "STATUS_PUBLISHED",
    "add_revision", "allowed_actions", "answer_from_spans", "embed_question",
    "find_existing", "get_faq",
    "insert_faq", "list_conflicts", "list_faq", "list_gate_log", "list_revisions",
    "log_gate", "published_rivals", "question_key", "rebind_sections",
    "resolve_conflict", "status_after_edit", "update_faq", "write_applicability",
]
