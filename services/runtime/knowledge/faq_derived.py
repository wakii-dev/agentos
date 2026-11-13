"""Rows DERIVED from one ``kb_faq`` row: its ways of asking (R-5) + its near-duplicate
flag (R-11) — spec ``docs/specs/kb-harness-hardening.html``, DDL in
``docs/_handoff/kb-harness-hardening-stage-0-done.md``.

Both artefacts are a **pure function of the stored row**, which is why they live
behind ONE seam (:func:`sync`) called by the two ``faq_store`` writers rather than by
each of the six places that publish/edit/approve/promote/restore an FAQ. Threading
them through every caller is how one path (the approval screen, say) silently stops
embedding paraphrases — the G5(a) failure this wave is fixing, one layer up.

**R-5 — every approved way of asking is scored.** ``kb_faq.paraphrases`` has existed
since ``knowledge_policy_kb_derived``; what never existed is a VECTOR for them, so T1
only ever compared the employee's question against the FAQ's *canonical* wording
(``kb_answer_router._FAQ_SQL``, measured: AF FPTShop #84/#124/#128 refused). Each
paraphrase becomes one ``kb_faq_variant`` row with its own embedding — one row per
vector because pgvector indexes a COLUMN — and the router takes the max over the
canonical column and those rows.

The canonical question is deliberately NOT copied in as a ``source='question'``
variant (stage 0 left the choice to this slice): it already has exactly one home,
``kb_faq.embedding``, which the serving SQL reads directly. Keeping it there means a
database where this wave's backfill has not run yet behaves exactly as before — no
silent recall change — and ``AND f.embedding IS NOT NULL`` stays the fail-closed lock
that keeps a gate-REJECTED row (written with no vector) unservable.

**R-11 — near-duplicate = a REVIEW FLAG, never an edit.** Two FAQs that read alike
but grant different things must both survive (different entitlement, same words), so
the newer row gets ``needs_dup_review`` + the pair + the score and HR decides. Exact
duplicates keep going through ``faq_store.find_existing`` / the publish gate
unchanged — this adds no second dedupe.

**R-26 (kb-harness-wave-4 T-9) — τ settled from measurement, kept at 0.90.** The flag
threshold ``config_flags_extra.KB_FAQ_NEAR_DUP_TAU_DEFAULT`` was re-measured on the
full CI corpus (N = 3 708 servable FAQs, ``…-stage-0-baseline.md`` §(a)): the
nearest-neighbour ``sim`` of :data:`_NEAREST_SQL` is heavily left-skewed toward 1.0
(median 0.937), the steepest separation band being 0.92–0.97. τ was NOT moved, and
the reasons are structural, not a tuning call: (1) optimal-τ precision/recall is
UNMEASURABLE — the corpus has no human "is this pair a true duplicate?" labels, so a
"better" value would be a guess; (2) the signal here is cosine question↔question,
which cannot say WHICH words collide — two rows that merely read alike sit at the same
sim as two genuinely redundant ones, so no scalar τ separates "same words, different
entitlement" from "redundant". Telling those apart needs a NEW signal (span/keyword
overlap) = a separate requirement, tracked as OQ-25 / TD-0580. A lower τ would only
widen the HR review queue with the very structural false positives it cannot resolve;
the full numbers live on the constant's comment.

Failure posture: a missing ``kb_faq_variant`` table RAISES (no try/except). The
degraded alternative — FAQ writes succeed while paraphrases quietly go unscored — is
the exact silent-wrong being removed here, and the table ships with the migration
that ``migrations.apply`` runs on every ``Store()`` construction.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any, Sequence

from . import faq_store
from .kb_acl_predicates import row_active
from services.runtime.migrations.kb_harness_hardening import VARIANT_SOURCES

logger = logging.getLogger(__name__)

#: ``kb_faq_variant.source`` written here. The other member of
#: :data:`~services.runtime.migrations.kb_harness_hardening.VARIANT_SOURCES`
#: (``question``) stays unused on purpose — see the module docstring; the vocabulary
#: is pinned by ``test_kb_faq_variants`` so the two cannot drift.
SOURCE_PARAPHRASE = "paraphrase"

#: Statuses whose FAQ may be a near-duplicate PARTNER (R-11). ``rejected`` rows are
#: excluded because the gate already threw them out — and they carry no embedding
#: anyway (``faq_publish._reject_faq``), so they could not be scored.
_DUP_PARTNER_EXCLUDED_STATUS = "rejected"

_ROW_SQL = """
    SELECT question, paraphrases, (embedding IS NOT NULL) AS has_embedding
      FROM kb_faq WHERE id = %(faq)s AND tenant_id = %(tenant)s
"""

#: Nearest OTHER servable-by-status FAQ of the SAME tenant, by cosine distance
#: between the two question embeddings. Same tenant only (not the visible-tenant set
#: of ADR-0067): a parent-tenant FAQ belongs to another owner, and HR cannot act on a
#: review item for content they do not maintain.
_NEAREST_SQL = """
    SELECT other.id, other.question,
           1 - (other.embedding <=> mine.embedding) AS sim
      FROM kb_faq mine, kb_faq other
     WHERE mine.id = %(faq)s AND mine.tenant_id = %(tenant)s
       AND mine.embedding IS NOT NULL
       AND other.tenant_id = mine.tenant_id
       AND other.id <> mine.id
       AND other.status <> %(excluded)s
       AND other.embedding IS NOT NULL
     ORDER BY other.embedding <=> mine.embedding, other.id
     LIMIT 1
"""


@dataclass(frozen=True)
class VariantPlan:
    """What :func:`sync_variants` WOULD do — the dry-run unit of the CLI backfill.

    ``missing`` are ways of asking with no usable vector yet (no row at all, or a row
    whose embedding a provider failure left NULL); ``stale`` are stored rows the FAQ
    no longer lists. Building this costs one SELECT and NO embedding call, which is
    what makes ``reembed --backfill-faq-variants`` free to run on a live corpus.
    """

    missing: tuple[str, ...] = ()
    stale: tuple[str, ...] = ()
    #: Rows already stored WITH a vector — nothing to do for these.
    present: int = 0


def ways_of_asking(question: str, paraphrases: Sequence[Any]) -> tuple[str, ...]:
    """The approved ways of asking that need their OWN vector, in listed order.

    Whitespace-collapsed (the shape ``_kb_faq_db`` already stores questions in), and
    reduced by ``faq_store.question_key`` identity: blanks, repeats and anything that
    IS the canonical question are dropped. The last one matters — the canonical
    wording is served from ``kb_faq.embedding``, so copying it here would put a
    second identical vector in the ANN index for no recall at all.

    Identity, not similarity: two differently-worded questions are two ways of
    asking, and deciding they "mean the same" is exactly the guess this table exists
    to avoid making.
    """
    seen = {faq_store.question_key(question)}
    out: list[str] = []
    for raw in paraphrases or ():
        text = " ".join(str(raw or "").split())
        key = faq_store.question_key(text)
        if not text or not key or key in seen:
            continue
        seen.add(key)
        out.append(text)
    return tuple(out)


def _faq_row(conn: Any, tenant_id: str, faq_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(_ROW_SQL, {"faq": int(faq_id), "tenant": tenant_id})
        row = cur.fetchone()
    return dict(row) if row else None


def plan(conn: Any, tenant_id: str, faq_id: int) -> VariantPlan:
    """Read-only diff between the FAQ's ways of asking and its stored vectors."""
    row = _faq_row(conn, tenant_id, faq_id)
    if row is None:
        return VariantPlan()
    wanted = ways_of_asking(str(row.get("question") or ""), row.get("paraphrases") or [])
    with conn.cursor() as cur:
        cur.execute(
            "SELECT text, (embedding IS NOT NULL) AS has_vec FROM kb_faq_variant "
            "WHERE faq_id = %(faq)s AND tenant_id = %(tenant)s "
            f"  AND {row_active('kb_faq_variant')}",  # an ETL-archived one is re-added
            {"faq": int(faq_id), "tenant": tenant_id})
        stored = {str(r["text"]): bool(r["has_vec"]) for r in cur.fetchall()}
    return VariantPlan(
        missing=tuple(t for t in wanted if not stored.get(t, False)),
        stale=tuple(t for t in stored if t not in wanted),
        present=sum(1 for t in wanted if stored.get(t, False)),
    )


def sync_variants(conn: Any, tenant_id: str, faq_id: int) -> dict[str, int]:
    """Make ``kb_faq_variant`` match the FAQ's ways of asking (R-5). Caller commits.

    Idempotent and countable: only the rows in :attr:`VariantPlan.missing` are
    embedded, and a removed paraphrase's row is DELETEd so a withdrawn wording cannot
    keep winning T1. A provider failure stores the row with a NULL embedding
    (``faq_store.embed_question`` returns ``None``) — unservable, visible, and picked
    up again by the next sync or by the CLI backfill, which is the same posture the
    canonical question's own embedding has.
    """
    todo = plan(conn, tenant_id, faq_id)
    if not todo.missing and not todo.stale:
        return {"added": 0, "removed": 0, "present": todo.present}
    with conn.cursor() as cur:
        if todo.stale:
            cur.execute(
                "DELETE FROM kb_faq_variant WHERE faq_id = %(faq)s "
                "AND tenant_id = %(tenant)s AND text = ANY(%(stale)s::text[])",
                {"faq": int(faq_id), "tenant": tenant_id, "stale": list(todo.stale)})
        for text in todo.missing:
            cur.execute(
                "INSERT INTO kb_faq_variant (tenant_id, faq_id, text, source, embedding) "
                "VALUES (%(tenant)s, %(faq)s, %(text)s, %(source)s, %(vec)s::vector) "
                "ON CONFLICT (faq_id, text) DO UPDATE SET embedding = EXCLUDED.embedding, "
                "    status = 'active'",
                {"tenant": tenant_id, "faq": int(faq_id), "text": text,
                 "source": SOURCE_PARAPHRASE,
                 "vec": faq_store._vector_literal(faq_store.embed_question(text))})
    return {"added": len(todo.missing), "removed": len(todo.stale),
            "present": todo.present}


def flag_near_duplicate(conn: Any, tenant_id: str, faq_id: int) -> dict[str, Any] | None:
    """Flag this FAQ for a duplicate check if a same-tenant neighbour is ≥ τ (R-11).

    The flag lands on the row being written — the NEWER of the pair by construction,
    since this runs right after its insert/regenerate — and the partner is left
    untouched: one review item per decision, reachable from the flagged side via
    ``near_dup_of``. Nothing is deleted or merged; both rows stay servable (the
    router filters ``needs_review``, deliberately NOT ``needs_dup_review``).

    Below τ the three columns are CLEARED, so editing a question until it is distinct
    retires a stale flag instead of leaving HR a review item that no longer holds.
    Written with a direct UPDATE rather than ``faq_store.update_faq`` because these
    columns are a derived judgement, not an edit: they must not bump ``revision``,
    ``updated_at`` or the row's place in the admin list.

    The flag condition is written POSITIVELY (``isfinite`` and ``>= τ``) on purpose: a
    degenerate vector (all zeros — a broken provider, or a fixture) makes pgvector's
    cosine distance NaN, and EVERY comparison with NaN is False. Phrased as
    ``score < tau: clear`` the code would fall through to the flag branch and try to
    store NaN, which the ``kb_faq_near_dup_score_chk`` CHECK refuses — i.e. an
    unanswerable similarity would have become a failed FAQ write (caught by
    ``test_kb_faq_lifecycle``). "No judgement possible" must mean "no flag".
    """
    from ..kb_settings_store import effective  # DB override → env seed (R-23)

    tau = float(effective("kb.faq.near_dup_tau"))
    with conn.cursor() as cur:
        cur.execute(_NEAREST_SQL, {"faq": int(faq_id), "tenant": tenant_id,
                                   "excluded": _DUP_PARTNER_EXCLUDED_STATUS})
        row = cur.fetchone()
        near = dict(row) if row else None
        score = float(near["sim"]) if near else 0.0
        if near is None or not (math.isfinite(score) and score >= tau):
            cur.execute(
                "UPDATE kb_faq SET needs_dup_review = FALSE, near_dup_of = NULL, "
                "    near_dup_score = NULL "
                "WHERE id = %(faq)s AND tenant_id = %(tenant)s "
                "  AND (needs_dup_review OR near_dup_of IS NOT NULL "
                "       OR near_dup_score IS NOT NULL)",
                {"faq": int(faq_id), "tenant": tenant_id})
            return None
        cur.execute(
            "UPDATE kb_faq SET needs_dup_review = TRUE, near_dup_of = %(other)s, "
            "    near_dup_score = %(score)s "
            "WHERE id = %(faq)s AND tenant_id = %(tenant)s RETURNING id",
            {"faq": int(faq_id), "tenant": tenant_id, "other": int(near["id"]),
             "score": score})
        if cur.fetchone() is None:
            return None
    logger.info("kb_faq %s flagged for duplicate review against %s (sim=%.3f, τ=%.2f)",
                faq_id, near["id"], score, tau)
    return {"near_dup_of": int(near["id"]), "near_dup_score": score,
            "question": str(near.get("question") or "")}


# ── R-4 (spec kb-faq-admin-restore): no near-duplicate pair inside one document batch ──

#: Pairwise question similarity among the FAQs of ONE document written in ONE gate run.
#: Same cosine as :data:`_NEAREST_SQL`, restricted to the batch (cross-document pairs keep
#: the v2 flag-only path above).
_BATCH_PAIRS_SQL = """
    SELECT a.id AS a, b.id AS b, 1 - (a.embedding <=> b.embedding) AS sim
      FROM kb_faq a JOIN kb_faq b ON a.id < b.id
     WHERE a.tenant_id = %(tenant)s AND b.tenant_id = %(tenant)s
       AND a.id = ANY(%(ids)s) AND b.id = ANY(%(ids)s)
       AND a.source_document_id = %(doc)s AND b.source_document_id = %(doc)s
       AND a.embedding IS NOT NULL AND b.embedding IS NOT NULL
"""
_BATCH_ROWS_SQL = """
    SELECT id, question, answer, answer_spans, status FROM kb_faq
     WHERE tenant_id = %(tenant)s AND id = ANY(%(ids)s) AND source_document_id = %(doc)s
"""
#: The document's OTHER live rows — kept partners a batch row is compared with. A re-derive
#: returns an unchanged kept FAQ as ``duplicate`` (not in the batch) while its held twin is
#: rewritten INTO the batch; comparing the batch only with itself would release the twin.
#: A row already held (candidate outside the chain, ``needs_dup_review``) is no anchor.
_ANCHORS_SQL = """
    SELECT id, question, answer, answer_spans, status FROM kb_faq
     WHERE tenant_id = %(tenant)s AND source_document_id = %(doc)s
       AND status = ANY(%(live)s) AND NOT (id = ANY(%(ids)s))
       AND NOT (status = 'candidate' AND approval_stage_id IS NULL
                AND coalesce(needs_dup_review, FALSE))
"""
#: Statuses a batch row may be held FROM: just published (no chain) or entering the chain.
_HOLDABLE = ("published", "candidate")
#: Statuses of a live anchor (served, or waiting in the chain).
_LIVE = ("published", "candidate", "changes_requested")


def gate_score(question: str, answer: str) -> tuple[int, int]:
    """Deterministic "which of two near-duplicates is the better FAQ" (R-4).

    ``(answer carries information, answer word count)``: an answer that is not a bare
    heading beats one that is, then the more complete answer wins. Ties go to the OLDER
    row (lower id) at the call site, so the outcome never depends on dict order."""
    from .faq_gate_text import is_heading_only

    words = len(str(answer or "").split())
    return (0 if is_heading_only(answer, min_words=0) else 1, words)


def select_batch_holds(rows: Sequence[dict[str, Any]], pairs: Sequence[dict[str, Any]],
                       tau: float, anchors: Sequence[dict[str, Any]] = (), *,
                       document_text: str = "",
                       token_overlap_min: float | None = None,
                       ) -> dict[int, tuple[int, float]]:
    """``{held_id: (kept_id, score)}`` — pure; the policy of R-4.

    ``anchors`` are rows that are kept whatever happens (the document's other live FAQ, a
    human-owned row): only ``rows`` can be held, and an anchor is their first rival.
    Rows are taken best-first (:func:`gate_score`, then lower id). A row whose question is
    ≥ τ to an already-kept row is held, UNLESS the two questions name different
    qualifiers (``faq_gate_text.missing_qualifiers`` either way: "level 2" vs "level 4",
    "nhân viên shop" vs "nhân viên nhà thuốc") — those read alike but grant different
    things, the exact case R-11 keeps both of. A non-finite score never holds anything.

    And the two must ANSWER the same thing (R-4 fix): their spans overlap on the source
    (:func:`faq_span_overlap.spans_overlap` on ``document_text``; rows carry
    ``answer_spans`` or just ``answer``). Cosine alone holds different template questions
    ("… có hiệu lực từ ngày nào?" vs "… áp dụng cho đối tượng nào?", golden T-11).

    And they must ask about the SAME thing (R-4 v2): neither question names a subject word
    the document contains and the other question lacks
    (:func:`faq_gate_text.distinct_subjects`). Cosine and span overlap both measure "same
    topic / same passage": one return-policy clause answers "Thuốc nhỏ mắt …?" and
    "Siro kháng sinh …?", which are two questions (kind dry-run 2026-10-23)."""
    from .faq_gate_text import distinct_subjects, document_words, missing_qualifiers
    from .faq_span_overlap import (
        SPAN_TOKEN_OVERLAP_MIN, answer_spans, norm_text, spans_overlap)

    doc_norm = norm_text(document_text)
    doc_words = document_words(document_text) if document_text else None
    overlap_min = SPAN_TOKEN_OVERLAP_MIN if token_overlap_min is None else token_overlap_min

    by_id = {int(r["id"]): r for r in (*anchors, *rows)}
    sim: dict[frozenset[int], float] = {}
    for p in pairs:
        score = float(p["sim"])
        if math.isfinite(score) and score >= tau:
            sim[frozenset((int(p["a"]), int(p["b"])))] = score
    kept: list[int] = [int(a["id"]) for a in anchors]
    order = sorted((i for i in {int(r["id"]) for r in rows} if i not in kept),
                   key=lambda i: (tuple(-v for v in gate_score(
                       str(by_id[i].get("question") or ""),
                       str(by_id[i].get("answer") or ""))), i))
    held: dict[int, tuple[int, float]] = {}
    for faq_id in order:
        q = str(by_id[faq_id].get("question") or "")
        rivals = [(sim[frozenset((faq_id, k))], k) for k in kept
                  if frozenset((faq_id, k)) in sim
                  and not missing_qualifiers(q, str(by_id[k].get("question") or ""))
                  and not missing_qualifiers(str(by_id[k].get("question") or ""), q)
                  and not distinct_subjects(q, str(by_id[k].get("question") or ""), doc_words)
                  and spans_overlap(answer_spans(by_id[faq_id]), answer_spans(by_id[k]),
                                    doc_norm, overlap_min)]
        if rivals:
            score, keeper = max(rivals)
            held[faq_id] = (keeper, score)
        else:
            kept.append(faq_id)
    return held


def hold_batch_duplicates(conn: Any, tenant_id: str, doc: dict[str, Any], report: Any, *,
                          actor: str, version: str = "") -> list[int]:
    """Keep the weaker of each same-document near-duplicate pair OUT of release (R-4).

    Called by ``faq_publish.publish_derived`` once per document batch, after every
    proposal was gated. A batch row is compared with the other batch rows AND with the
    document's other live FAQ (:data:`_ANCHORS_SQL` — never held here), so the next
    derivation of the document cannot release a twin held by the previous one. A held row becomes ``candidate`` OUTSIDE the approval chain
    (``approval_stage_id`` NULL, so neither a per-document release nor T1 serves it) with
    ``needs_dup_review`` + the kept partner + the score, and a journal line
    (``superseded`` / ``duplicate``) — HR can review it and re-submit. It is removed from
    ``report.published_faq_ids`` and listed in ``report.needs_review_ids``. Caller commits."""
    from ..kb_settings_store import effective
    from . import faq_gate as gate

    ids = sorted({int(i) for i in getattr(report, "published_faq_ids", ())})
    if not ids:
        return []
    params = {"tenant": tenant_id, "ids": ids, "doc": int(doc["id"]), "live": list(_LIVE)}
    with conn.cursor() as cur:
        cur.execute(_BATCH_ROWS_SQL, params)
        rows = [dict(r) for r in cur.fetchall() if str(r["status"]) in _HOLDABLE]
        cur.execute(_ANCHORS_SQL, params)
        anchors = [dict(r) for r in cur.fetchall()]
        if len(rows) + len(anchors) < 2:
            return []
        cur.execute(_BATCH_PAIRS_SQL, {**params, "ids": ids + [int(a["id"]) for a in anchors]})
        pairs = [dict(r) for r in cur.fetchall()]
    # The source the spans are located in: the caller's loaded document, else the
    # tenant-scoped canonical read (never an unscoped kb_document lookup).
    source = doc if "content" in doc else (gate.load_document(conn, tenant_id, int(doc["id"]))
                                           or {})
    holds = select_batch_holds(rows, pairs, float(effective("kb.faq.near_dup_tau")), anchors,
                               document_text=str(source.get("content") or ""))
    for faq_id, (keeper, score) in sorted(holds.items()):
        faq_store.add_revision(conn, tenant_id, faq_id, note="giữ lại: trùng gần cùng văn bản",
                               edited_by=actor)
        faq_store.update_faq(conn, tenant_id, faq_id, status=faq_store.STATUS_CANDIDATE,
                             approval_stage_id=None, bump_revision=True)
        with conn.cursor() as cur:  # derived judgement columns — same direct write as R-11
            cur.execute(
                "UPDATE kb_faq SET needs_dup_review = TRUE, near_dup_of = %(other)s, "
                "    near_dup_score = %(score)s WHERE id = %(faq)s AND tenant_id = %(tenant)s",
                {"faq": faq_id, "tenant": tenant_id, "other": keeper, "score": score})
        faq_store.log_gate(
            conn, tenant_id, subject_kind=gate.SUBJECT_FAQ, decision="superseded",
            subject_id=faq_id, document_id=int(doc["id"]), reason_code=gate.REASON_DUPLICATE,
            detail=f"trùng gần ({score:.3f}) với FAQ #{keeper} cùng văn bản — giữ lại chờ HR xem",
            gate_version=version, actor=actor)
    held = sorted(holds)
    if held:
        report.published_faq_ids[:] = [i for i in report.published_faq_ids if i not in holds]
        report.needs_review_ids.extend(held)
        logger.info("kb_faq doc=%s: %d near-duplicate(s) held from release %s",
                    doc["id"], len(held), held)
    return held


def sync(conn: Any, tenant_id: str, faq_id: int) -> dict[str, Any]:
    """Bring both derived artefacts of one FAQ row in step (R-5 + R-11).

    The single seam ``faq_store.insert_faq`` / ``update_faq`` call after a write that
    touched a question, its paraphrases or its embedding. Caller commits.

    A row with NO question vector keeps NO derived rows at all — see the body for
    why that is the invariant rather than a special case.
    """
    row = _faq_row(conn, tenant_id, faq_id)
    if row is None:
        return {"added": 0, "removed": 0, "present": 0, "near_dup": None}
    if not row.get("has_embedding"):
        # The row carries no question vector: a gate-REJECTED proposal is written
        # that way on purpose and can never be served (``f.embedding IS NOT NULL``).
        # So its ways of asking must not sit in the ANN index either — the invariant
        # is "a variant row exists only alongside a question vector" — and there is
        # nothing to measure a near-duplicate against. A later successful re-embed
        # passes through ``_DERIVED_INPUTS`` and builds them again.
        return {**_drop_all_variants(conn, tenant_id, faq_id), "near_dup": None}
    return {**sync_variants(conn, tenant_id, faq_id),
            "near_dup": flag_near_duplicate(conn, tenant_id, faq_id)}


def _drop_all_variants(conn: Any, tenant_id: str, faq_id: int) -> dict[str, int]:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM kb_faq_variant WHERE faq_id = %(faq)s "
                    "AND tenant_id = %(tenant)s RETURNING id",
                    {"faq": int(faq_id), "tenant": tenant_id})
        return {"added": 0, "removed": len(cur.fetchall()), "present": 0}


def backfill(conn: Any, *, apply: bool = False, tenant_id: str | None = None,
             batch_size: int = 50) -> dict[str, Any]:
    """Give the EXISTING corpus its ways-of-asking vectors (R-5). Dry-run by default.

    Walks every FAQ that could be served (``status <> 'rejected'`` + a question
    vector, the eligibility ``reembed.TABLES`` already uses for ``kb_faq``) and
    reports the counts :class:`VariantPlan` measures. With ``apply=False`` NOTHING is
    written and no embedding provider is called, so it is safe on a live corpus;
    ``apply=True`` writes and commits every ``batch_size`` FAQs, which makes a long
    run resumable — a re-run only embeds what is still missing.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, tenant_id FROM kb_faq "
            " WHERE status <> %(excluded)s AND embedding IS NOT NULL "
            "   AND (%(tenant)s::text IS NULL OR tenant_id = %(tenant)s) "
            " ORDER BY id",
            {"excluded": _DUP_PARTNER_EXCLUDED_STATUS, "tenant": tenant_id})
        rows = [(int(r["id"]), str(r["tenant_id"])) for r in cur.fetchall()]
    totals = {"faq": len(rows), "missing": 0, "stale": 0, "present": 0,
              "added": 0, "removed": 0, "apply": bool(apply)}
    for index, (faq_id, tenant) in enumerate(rows, start=1):
        todo = plan(conn, tenant, faq_id)
        totals["missing"] += len(todo.missing)
        totals["stale"] += len(todo.stale)
        totals["present"] += todo.present
        if apply:
            written = sync_variants(conn, tenant, faq_id)
            totals["added"] += written["added"]
            totals["removed"] += written["removed"]
            if index % max(1, int(batch_size)) == 0:
                conn.commit()
    if apply:
        conn.commit()
    logger.info("kb_faq_variant backfill %s", totals)
    return totals


__all__ = ["SOURCE_PARAPHRASE", "VARIANT_SOURCES", "VariantPlan", "backfill",
           "flag_near_duplicate", "gate_score", "hold_batch_duplicates", "plan",
           "select_batch_holds", "sync", "sync_variants", "ways_of_asking"]
