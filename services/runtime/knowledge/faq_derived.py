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
           "flag_near_duplicate", "plan", "sync", "sync_variants", "ways_of_asking"]
