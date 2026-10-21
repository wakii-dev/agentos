"""Bind each FAQ of a re-ingested document to the section that PROVES its answer.

Why ``(document_id, section_ord)`` stopped being a key
-----------------------------------------------------
``kb_section.id`` does not survive an ingest (``doc_ingest.clear_partial`` DELETEs the
rows and ``write_sections`` re-INSERTs fresh ``BIGSERIAL`` ids), so ``kb_faq`` carries
``section_ord`` and the pointer used to be re-resolved from ``(document_id, ord)``
alone (R-23). That key is only durable while the LAYOUT is. R-9 (header/footer,
watermark, table-of-contents, table and page-marker cleanup) changes how a document
splits: measured on kind, ``reembed --rechunk`` predicted **2128 → 2353 sections** over
the stored corpus with **371 published FAQ** bound by ord. An ord that still exists
therefore now addresses a DIFFERENT section — and the ord-only UPDATE re-binds onto it
"successfully". The FAQ keeps serving its answer under someone else's breadcrumb:
silent-wrong at a boundary, which the harness must never do (rules.md §0 invariant 4).

What replaces it
----------------
The binding is PROVED, never assumed. An FAQ is re-bound to the new section that
contains its ``answer_spans`` — the very spans the publish gate verified, matched with
the gate's own matcher (:func:`faq_gate.verify_spans`, whitespace-normalised). There is
no second matcher here on purpose: the thing that made a span servable has to be the
thing that re-finds it. The old ord is demoted to a TIE-BREAKER between several exact
matches.

Four outcomes, all counted, all reported by the dry-run (``kb_reingest.plan_for``) AND
the apply path (``kb_reingest.rebind_faq``) so the prediction can be checked:

``same``         proved, and the proof sits at the ord the row already had.
``moved``        proved at a DIFFERENT ord ⇒ ``section_id`` + ``section_ord`` +
                 ``section_path`` are CORRECTED. This is the mis-binding being fixed.
``needs_review`` searched and NOT proved — the span is gone, or several sections match
                 and the old ord is not one of them. The row is flagged
                 ``needs_review`` with a reason code, which takes it out of T1 by
                 construction (``kb_answer_router._FAQ_SQL`` filters ``NOT
                 f.needs_review``), and keeps NO pointer. Never a wrong pointer.
``unverified``   nothing to search WITH: the row carries no ``answer_spans`` (a legacy
                 or hand-written row — a human may reword, so its answer was never
                 verbatim). The durable key is all such a row ever had, so it is used
                 — and counted, so "how many bindings are unproved" is a number in the
                 report instead of an assumption. The same split the edit screen
                 already makes: ``_kb_faq_db.restore`` verifies SPANS when they exist
                 and falls back to claim-checking when they do not.

Scope: rows a reader can still reach (``published``) or that are waiting to
(``candidate`` / ``changes_requested``). ``rejected`` rows hold no embedding,
``retracted`` / ``archived`` rows are out of service, and both ``restore`` and
``acknowledge`` re-verify against the LIVE source before anything returns to T1 — so
leaving them unbound cannot leak a stale citation, while flagging them would add a
``needs_review`` row that ``acknowledge`` would happily publish.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from . import faq_gate as gate
from .kb_acl_predicates import row_active

logger = logging.getLogger(__name__)

OUTCOME_SAME = "same"
OUTCOME_MOVED = "moved"
OUTCOME_NEEDS_REVIEW = "needs_review"
OUTCOME_UNVERIFIED = "unverified"
#: Report key order — also the vocabulary callers aggregate on.
OUTCOMES: tuple[str, ...] = (OUTCOME_SAME, OUTCOME_MOVED, OUTCOME_NEEDS_REVIEW,
                             OUTCOME_UNVERIFIED)

#: ``needs_review_reason`` written when a binding cannot be proved. Both are members of
#: the EXISTING ``faq_gate.REASONS`` vocabulary on purpose: it is a Prometheus label and
#: a UI copy key (bounded cardinality), and both already carry Vietnamese copy in
#: ``kbFaqApi.GATE_REASON_LABELS`` — a freshly minted code would print raw to admins.
#: ``source_changed`` = the proven text is no longer in the document (same code
#: ``faq_publish._reconcile_existing`` and ``supersede_cascade`` use for exactly that).
#: ``section_missing`` = the source section cannot be NAMED: several sections match and
#: none is the old ord, or the row's ord no longer exists at all.
REASON_SPAN_GONE = gate.REASON_SOURCE_CHANGED
REASON_NO_UNIQUE_SECTION = gate.REASON_SECTION_MISSING

#: ``kb_faq.status`` values this pass touches (see the module docstring).
BINDABLE_STATUSES: tuple[str, ...] = ("published", "candidate", "changes_requested")

#: ``kb_gate_log.actor`` for a demotion written by this pass.
ACTOR = "kb_reingest"

_FAQ_SQL = """
SELECT id, question, answer_spans, section_ord, status, needs_review
  FROM kb_faq
 WHERE source_document_id = %(doc)s AND tenant_id = %(tenant)s
   AND status = ANY(%(statuses)s)
   AND (NOT %(unbound_only)s OR section_id IS NULL)
 ORDER BY id
"""

_DOC_SQL = """
SELECT c.tenant_id, d.content FROM kb_document d
  JOIN kb_collection c ON c.id = d.collection_id
 WHERE d.id = %s
"""


@dataclass(frozen=True)
class Candidate:
    """One NEW section an FAQ could bind to.

    ``text`` empty means the section exists but its text could not be recovered (the
    hash tripwire in :func:`faq_gate.load_sections` fired, or the document holds no
    content): it can still receive an unprovable by-ord binding, but it can never win a
    span match — absence of text is not evidence of absence of the span.
    """

    ord: int
    text: str = ""
    section_path: str = ""
    section_id: int | None = None


@dataclass(frozen=True)
class FaqRow:
    """The half of a ``kb_faq`` row that decides a binding."""

    faq_id: int
    spans: tuple[str, ...] = ()
    section_ord: int | None = None
    status: str = ""
    question: str = ""
    needs_review: bool = False


@dataclass(frozen=True)
class Decision:
    """What to do with one FAQ. ``target is None`` ⇔ ``outcome == needs_review``."""

    faq: FaqRow
    outcome: str
    target: Candidate | None = None
    reason: str = ""
    #: How many sections contained every span (0 when there was nothing to search).
    matched: int = 0

    @property
    def detail(self) -> str:
        """Vietnamese one-liner for ``kb_gate_log.detail`` / the ops report."""
        if self.outcome == OUTCOME_MOVED and self.target is not None:
            return (f"đoạn trích chuyển từ mục ord={self.faq.section_ord} sang "
                    f"ord={self.target.ord} ({self.target.section_path})")
        if self.reason == REASON_SPAN_GONE:
            return ("không còn mục nào chứa nguyên văn đáp án sau khi nạp lại — "
                    "tạm gỡ khỏi T1 để người kiểm tra")
        if self.reason == REASON_NO_UNIQUE_SECTION and self.matched > 1:
            return (f"{self.matched} mục cùng chứa nguyên văn đáp án và không mục nào "
                    f"là ord={self.faq.section_ord} — không xác định được mục nguồn")
        if self.reason == REASON_NO_UNIQUE_SECTION:
            return (f"không còn mục ord={self.faq.section_ord} và không có đoạn trích "
                    f"để đối chiếu")
        return ""


# ── the rule (pure: no DB, no LLM, no config) ───────────────────────────────


def decide(faq: FaqRow, candidates: Sequence[Candidate]) -> Decision:
    """Where ``faq`` belongs among the NEW ``candidates``. Deterministic."""
    searchable = [c for c in candidates if c.text.strip()]
    if faq.spans and searchable:
        hits = [c for c in searchable if gate.verify_spans(c.text, faq.spans).ok]
        if len(hits) == 1:
            return _bound(faq, hits[0], matched=1)
        if hits:
            # Several sections quote the same words (an annex repeating an article, a
            # table row duplicated across sheets). The old ord is admissible ONLY as a
            # tie-breaker between exact matches — never as a reason to prefer a
            # section that does not contain the answer.
            keep = next((c for c in hits if c.ord == faq.section_ord), None)
            if keep is not None:
                return _bound(faq, keep, matched=len(hits))
            return Decision(faq, OUTCOME_NEEDS_REVIEW, reason=REASON_NO_UNIQUE_SECTION,
                            matched=len(hits))
        return Decision(faq, OUTCOME_NEEDS_REVIEW, reason=REASON_SPAN_GONE)
    by_ord = next((c for c in candidates if c.ord == faq.section_ord), None)
    if by_ord is None:
        return Decision(faq, OUTCOME_NEEDS_REVIEW, reason=REASON_NO_UNIQUE_SECTION)
    return Decision(faq, OUTCOME_UNVERIFIED, target=by_ord)


def _bound(faq: FaqRow, target: Candidate, *, matched: int) -> Decision:
    outcome = OUTCOME_SAME if target.ord == faq.section_ord else OUTCOME_MOVED
    return Decision(faq, outcome, target=target, matched=matched)


def counts(decisions: Iterable[Decision]) -> dict[str, int]:
    """``{outcome: n}`` over every outcome, zeros included (a stable report shape)."""
    out = {name: 0 for name in OUTCOMES}
    for decision in decisions:
        out[decision.outcome] = out.get(decision.outcome, 0) + 1
    return out


# ── loading ─────────────────────────────────────────────────────────────────


def _spans(raw: Any) -> tuple[str, ...]:
    """``kb_faq.answer_spans`` (JSONB array) as the gate's span list."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return ()
    if not isinstance(raw, list):
        return ()
    return tuple(s.strip() for s in raw if isinstance(s, str) and s.strip())


def load_faqs(conn: Any, tenant_id: str, document_id: int, *,
              unbound_only: bool) -> list[FaqRow]:
    """This document's FAQ rows, oldest id first.

    ``unbound_only`` is the difference between the two call sites, and it is what makes
    the apply path idempotent: AFTER the re-ingest every pointer is NULL (the FK is
    ``ON DELETE SET NULL``), so the pass picks up exactly the rows it has to re-resolve
    and a second run picks up none. The dry-run runs BEFORE the delete, when the
    pointers are still set, so it must look at all of them — the same set.
    """
    with conn.cursor() as cur:
        cur.execute(_FAQ_SQL, {"doc": int(document_id), "tenant": tenant_id,
                               "statuses": list(BINDABLE_STATUSES),
                               "unbound_only": bool(unbound_only)})
        rows = [dict(r) for r in cur.fetchall()]
    return [
        FaqRow(faq_id=int(r["id"]), spans=_spans(r["answer_spans"]),
               section_ord=None if r["section_ord"] is None else int(r["section_ord"]),
               status=str(r["status"] or ""), question=str(r["question"] or ""),
               needs_review=bool(r["needs_review"]))
        for r in rows
    ]


def candidates_from_sections(sections: Iterable[Any]) -> list[Candidate]:
    """:class:`structure.Section` → candidates — the DRY-RUN view.

    The dry-run runs before anything is written, so there are no ``kb_section`` ids
    yet; the text, however, is the final one (``plan_for`` splits the re-parsed
    original with today's splitter), which is why the prediction and the apply path
    agree.
    """
    return [Candidate(ord=int(s.ord), text=str(s.text or ""),
                      section_path=str(s.section_path or "")) for s in sections]


def load_candidates(conn: Any, tenant_id: str, document_id: int,
                    content: str) -> list[Candidate]:
    """The document's CURRENT ``kb_section`` rows, with text where recoverable.

    Text comes from :func:`faq_gate.load_sections` — the gate's own loader, so the
    splitter AND the ``content_hash`` tripwire are the ones that proved the spans in
    the first place (no second splitter, no second hash rule). The row list is read
    separately so that a section whose text cannot be recovered still EXISTS as a
    candidate; dropping it would silently turn "cannot verify" into "ord is gone".
    """
    texts = gate.load_sections(conn, tenant_id, int(document_id), content or "")
    with conn.cursor() as cur:
        cur.execute("SELECT id, ord, section_path FROM kb_section "
                    f"WHERE document_id = %s AND tenant_id = %s AND {row_active('kb_section')} "
                    "ORDER BY ord",
                    (int(document_id), tenant_id))
        rows = [dict(r) for r in cur.fetchall()]
    return [
        Candidate(ord=int(r["ord"]), section_id=int(r["id"]),
                  section_path=str(r["section_path"] or ""),
                  text=str((texts.get(int(r["ord"])) or {}).get("text") or ""))
        for r in rows
    ]


def _document(conn: Any, document_id: int,
              tenant_id: str | None) -> tuple[str, str]:
    """``(tenant_id, content)`` of a document. Raises when it is not there."""
    with conn.cursor() as cur:
        cur.execute(_DOC_SQL, (int(document_id),))
        row = cur.fetchone()
    if row is None:
        raise ValueError(f"không tìm thấy kb_document {document_id}")
    tenant = tenant_id or str(dict(row)["tenant_id"] or "")
    return tenant, str(dict(row)["content"] or "")


# ── writing ─────────────────────────────────────────────────────────────────


def _gate_version() -> str:
    from services.api.config_flags_extra import kb_gate_version

    return kb_gate_version()


def apply_decisions(conn: Any, tenant_id: str, document_id: int,
                    decisions: Sequence[Decision]) -> dict[str, Any]:
    """Write every decision. Caller commits.

    A bound row gets the ``section_id`` / ``section_ord`` / ``section_path`` of the
    section that proved it, so ``moved`` CORRECTS the durable key instead of leaving a
    pointer that merely resolves. An unproved row is flagged and keeps no pointer; the
    flag is written only when it is not already set, both to stay idempotent (a second
    run must not append another journal row) and to preserve another check's reason,
    e.g. ``faq_clean``'s ``tone_pronoun`` — the row is already out of T1 either way.
    """
    from . import faq_store

    version = _gate_version()
    unbound: list[dict[str, Any]] = []
    for decision in decisions:
        faq = decision.faq
        if decision.target is not None:
            target = decision.target
            fields: dict[str, Any] = {"section_ord": int(target.ord),
                                      "section_path": target.section_path}
            if target.section_id is not None:
                fields["section_id"] = int(target.section_id)
            faq_store.update_faq(conn, tenant_id, faq.faq_id, **fields)
            if decision.outcome == OUTCOME_MOVED:
                logger.info("faq_rebind faq=%s %s", faq.faq_id, decision.detail)
            continue
        if not faq.needs_review:
            faq_store.update_faq(conn, tenant_id, faq.faq_id, needs_review=True,
                                 needs_review_reason=decision.reason)
            faq_store.log_gate(
                conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                decision=gate.DECISION_RETRACTED, subject_id=faq.faq_id,
                document_id=int(document_id), reason_code=decision.reason,
                detail=decision.detail, gate_version=version, actor=ACTOR)
        if faq.status == faq_store.STATUS_PUBLISHED:
            # The acceptance check of R-23, kept on PUBLISHED rows only: those are the
            # answers that were being served, so this list is what makes the CLI exit
            # non-zero. A candidate pulled for review was never in T1.
            unbound.append({"id": faq.faq_id, "question": faq.question,
                            "section_ord": faq.section_ord, "reason": decision.reason})
    tally = counts(decisions)
    return {
        "counts": tally,
        "rebound": tally[OUTCOME_SAME] + tally[OUTCOME_MOVED] + tally[OUTCOME_UNVERIFIED],
        "unbound": unbound,
    }


# ── entry points ────────────────────────────────────────────────────────────


def plan(conn: Any, tenant_id: str, document_id: int,
         candidates: Sequence[Candidate]) -> list[Decision]:
    """What a re-ingest WOULD do to this document's FAQ. Reads only, never writes."""
    return [decide(faq, candidates)
            for faq in load_faqs(conn, tenant_id, document_id, unbound_only=False)]


def rebind(conn: Any, document_id: int,
           tenant_id: str | None = None) -> dict[str, Any]:
    """Re-bind one document's FAQ after a re-ingest. Writes; the caller commits.

    Returns ``{"counts": {outcome: n}, "rebound": n, "unbound": [{id, …}]}`` —
    ``rebound`` counts the pointers written (proved or carried over by ord) and
    ``unbound`` the PUBLISHED rows that left T1 because nothing proved them.
    """
    tenant, content = _document(conn, document_id, tenant_id)
    candidates = load_candidates(conn, tenant, document_id, content)
    decisions = [decide(faq, candidates)
                 for faq in load_faqs(conn, tenant, document_id, unbound_only=True)]
    report = apply_decisions(conn, tenant, document_id, decisions)
    logger.info("faq_rebind doc=%s rebound=%s %s unbound=%s", document_id,
                report["rebound"], report["counts"], len(report["unbound"]))
    return report


__all__ = [
    "ACTOR", "BINDABLE_STATUSES", "OUTCOMES", "OUTCOME_MOVED", "OUTCOME_NEEDS_REVIEW",
    "OUTCOME_SAME", "OUTCOME_UNVERIFIED", "REASON_NO_UNIQUE_SECTION", "REASON_SPAN_GONE",
    "Candidate", "Decision", "FaqRow", "apply_decisions", "candidates_from_sections",
    "counts", "decide", "load_candidates", "load_faqs", "plan", "rebind",
]
