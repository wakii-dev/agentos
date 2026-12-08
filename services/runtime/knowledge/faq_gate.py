"""Automatic publish gate for derived knowledge (spec R-24, R-25, T-17; ADR-0055 §3).

**There is no human reviewer** (B 2026-10-07), so this gate is the only thing
standing between a model's proposal and an employee reading it as policy. It is
therefore 100% deterministic — no LLM, no thresholds, no "probably fine". Every
check either proves its claim against the source text or rejects.

The five conditions of R-24 / ADR-0055 §3.3, in the order they are evaluated:

1. **Answer is verbatim** — every span of a generated FAQ must appear in the source
   section after whitespace normalisation (``grounding.verify_span``). The displayed
   answer is exactly those spans joined, so no model prose can reach a reader.
2. **Fact value is grounded** — ``value`` (and ``unit`` when given) must sit inside
   ``evidence_span``, which must itself be verbatim, and must match the declared
   ``value_type`` (number / money / duration / date / text).
3. **Scope matches the source config** — applicability comes from the document's
   ``kb_applicability`` rows; an extracted scope that disagrees blocks publication
   (never silently overrides, ADR-0054 §4).
4. **No contradiction** — same question (or fact attribute) + overlapping scope +
   different answer among ``published`` rows ⇒ ``kb_conflict`` and BOTH sides are
   pulled from T1 until the sources are fixed (R-25).
5. **Source is live** — the document must be ``ready`` and inside its effective
   window; otherwise nothing derived from it may be published.

A sixth, structural condition is enforced by construction: a document with no
applicability scope yields nothing (``no_scope``), because an unlabelled answer must
never be served (R-17).

Manual edits (R-28) do not pass condition 1 — a human may rewrite the wording — but
they MUST pass :func:`verify_manual_claims`: every number and date in the edited
answer has to exist in the source section. That is the same claim extractor the T2
verifier uses, so a hand-written answer can never introduce a figure the policy does
not contain.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Sequence

from services.runtime.migrations._kb_vocab import (
    LIFECYCLE_EFFECTIVE, LIFECYCLE_PENDING_EFFECTIVE,
)

from .kb_acl_predicates import row_active

logger = logging.getLogger(__name__)

SUBJECT_FAQ = "faq"
SUBJECT_FACT = "fact"

DECISION_PUBLISHED = "published"
DECISION_REJECTED = "rejected"
DECISION_RETRACTED = "retracted"
DECISION_RESTORED = "restored"
#: R-32 — a human soft-deleted ONE FAQ. The verdict the single journal writer records
#: so the audit trail survives the removal; the status it drives
#: (``kb_faq_delete_wave4.STATUS_DELETED``) sits in no ``faq_lifecycle`` restore query,
#: so a source-document archive→restore cycle can never resurrect a deleted row. This
#: is the "one new verdict in GATE_DECISIONS" of R-32 (vocabulary widened by the
#: migration; this is its gate-layer name).
DECISION_DELETED = "deleted"

#: Bounded reason vocabulary — used as a Prometheus label and as a UI copy key, so
#: it must never carry free text (R-10 label cardinality).
REASON_OK = "ok"
REASON_ANSWER_EMPTY = "answer_empty"
REASON_ANSWER_NOT_VERBATIM = "answer_not_verbatim"
REASON_CLAIM_NOT_IN_SOURCE = "claim_not_in_source"
REASON_FACT_UNVERIFIED = "fact_value_unverified"
REASON_SCOPE_MISMATCH = "scope_mismatch"
REASON_NO_SCOPE = "no_scope"
REASON_CONFLICT = "conflict"
REASON_SOURCE_NOT_LIVE = "source_not_effective"
REASON_SOURCE_CHANGED = "source_changed"
REASON_SECTION_MISSING = "section_missing"
REASON_DUPLICATE = "duplicate"
REASON_FEEDBACK = "negative_feedback"
REASON_MANUAL = "manual"
#: spec kb-faq-admin-restore R-3 (RCA F-6) — the answer is only a heading / lead-in
#: ("Đối với CBNV level 2:"), and the question dropped a qualifier its heading chain or
#: lead-in states ("level 2"). Both detectors: :mod:`faq_gate_text` (shared with the golden).
REASON_ANSWER_HEADING_ONLY = "answer_heading_only"
REASON_QUESTION_MISSING_QUALIFIER = "question_missing_qualifier"

REASONS: tuple[str, ...] = (
    REASON_OK, REASON_ANSWER_EMPTY, REASON_ANSWER_NOT_VERBATIM,
    REASON_CLAIM_NOT_IN_SOURCE, REASON_FACT_UNVERIFIED, REASON_SCOPE_MISMATCH,
    REASON_NO_SCOPE, REASON_CONFLICT, REASON_SOURCE_NOT_LIVE, REASON_SOURCE_CHANGED,
    REASON_SECTION_MISSING, REASON_DUPLICATE, REASON_FEEDBACK, REASON_MANUAL,
    REASON_ANSWER_HEADING_ONLY, REASON_QUESTION_MISSING_QUALIFIER,
)

#: Reject reasons a GENERATED proposal may be re-asked about (spec kb-harness-hardening
#: R-12, :func:`faq_gen.revise_proposal`). Both say "this SPAN is wrong" — the question
#: itself is still answerable from the section, so dropping the proposal loses recall for
#: a mistake the proposer can fix. Every OTHER reason is a refusal about the SUBJECT
#: (conflict, scope, missing section, a human's edit) where re-asking would be wrong:
#: a second opinion from the model must never overrule the gate's judgement on those.
#: R-3 adds the two answer-quality reasons: the section still answers the question, the
#: proposer picked a heading instead of the clause under it (or lost the qualifier), so a
#: re-ask costs ≤2 bounded calls and can recover the FAQ instead of dropping it.
REVISABLE_REASONS: tuple[str, ...] = (
    REASON_ANSWER_NOT_VERBATIM, REASON_ANSWER_EMPTY,
    REASON_ANSWER_HEADING_ONLY, REASON_QUESTION_MISSING_QUALIFIER,
)

#: ``kb_fact.value_type`` → the ``grounding.verify_span`` field type that grounds it.
_FIELD_TYPE = {"number": "number", "money": "number", "duration": "number",
               "date": "date", "text": "string"}

_WS = re.compile(r"\s+")
_GROUPED = re.compile(r"^[+-]?\d{1,3}(?:\.\d{3})+$")
_PLAIN = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")

_DOC_SQL = """
    SELECT d.id, d.content, d.status, d.doc_code, d.title,
           d.effective_from, d.effective_to, d.lifecycle_status,
           (SELECT array_agg(ap.scope_id ORDER BY ap.scope_id) FROM kb_applicability ap
             WHERE ap.status = 'active' AND ap.subject_kind = 'document' AND ap.subject_id = d.id) AS scope_ids
    FROM kb_document d
    JOIN kb_collection c ON c.id = d.collection_id
    WHERE d.id = %(doc)s AND c.tenant_id = %(tenant)s
"""


#: Lifecycle states in which a managed document is a live FAQ source (R-11, D-1).
LIVE_LIFECYCLE = (LIFECYCLE_PENDING_EFFECTIVE, LIFECYCLE_EFFECTIVE)


@dataclass(frozen=True)
class GateOutcome:
    """One condition's verdict. ``detail`` is human-readable Vietnamese for the log."""

    ok: bool
    reason: str = REASON_OK
    detail: str = ""


@dataclass
class GateReport:
    """What one gate run did. Counters are the admin screen's summary line."""

    published_faq_ids: list[int] = field(default_factory=list)
    rejected_faq_ids: list[int] = field(default_factory=list)
    published_fact_ids: list[int] = field(default_factory=list)
    rejected_fact_ids: list[int] = field(default_factory=list)
    retracted_ids: list[int] = field(default_factory=list)
    conflict_ids: list[int] = field(default_factory=list)
    needs_review_ids: list[int] = field(default_factory=list)
    #: Rows the run left untouched because they already say the same thing (dedupe)
    #: or because they are a protected manual edit. Kept per TABLE: an FAQ id and a
    #: fact id are different keyspaces and must never share one list.
    duplicate_faq_ids: list[int] = field(default_factory=list)
    duplicate_fact_ids: list[int] = field(default_factory=list)
    skipped_reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "published_faq": len(self.published_faq_ids),
            "rejected_faq": len(self.rejected_faq_ids),
            "published_fact": len(self.published_fact_ids),
            "rejected_fact": len(self.rejected_fact_ids),
            "retracted": len(self.retracted_ids),
            "conflicts": len(self.conflict_ids),
            "needs_review": len(self.needs_review_ids),
            "duplicate_faq": len(self.duplicate_faq_ids),
            "duplicate_fact": len(self.duplicate_fact_ids),
            "published_faq_ids": list(self.published_faq_ids),
            "skipped_reason": self.skipped_reason,
        }


def _norm(text: str) -> str:
    return _WS.sub(" ", str(text or "").strip())


# ── condition 1: the answer is the source's own words ────────────────────────


def verify_spans(section_text: str, spans: Sequence[str]) -> GateOutcome:
    """Condition 1 — every span appears verbatim in ``section_text``."""
    from services.runtime.ai.eval.grounding import verify_span

    cleaned = [s for s in (str(x).strip() for x in spans or []) if s]
    if not cleaned:
        return GateOutcome(False, REASON_ANSWER_EMPTY, "đáp án rỗng")
    for span in cleaned:
        result = verify_span(section_text, span, {"quote": span}, "string")
        if result.get("status") != "verified":
            return GateOutcome(
                False, REASON_ANSWER_NOT_VERBATIM,
                f"đoạn trích không có nguyên văn trong mục nguồn: “{span[:120]}”")
    return GateOutcome(True)


# ── condition 1b: the answer says something, the question stands alone (R-3) ──


def verify_answer_quality(question: str, answer_spans: Sequence[str], *,
                          heading_lines: Sequence[str] = (), qualifier_context: str = "",
                          scopes: Sequence[Any] = (),
                          min_words: int | None = None) -> GateOutcome:
    """R-3 — deterministic, no LLM. Run AFTER :func:`verify_spans` passed.

    * ``answer_heading_only`` — every answer line is a ``…:`` lead-in or repeats a
      heading line, or the answer has fewer than ``kb.faq.answer_min_words`` words;
    * ``question_missing_qualifier`` — ``qualifier_context`` (heading chain + lead-ins)
      names a rank / audience / business unit the question does not.
    """
    from . import faq_gate_text as text
    from .faq_store import answer_from_spans

    answer = answer_from_spans(answer_spans)
    if text.is_heading_only(answer, context_lines=heading_lines, min_words=min_words):
        return GateOutcome(False, REASON_ANSWER_HEADING_ONLY,
                           f"đáp án chỉ là tiêu đề/câu dẫn, chưa có nội dung: “{answer[:120]}”")
    missing = text.missing_qualifiers(question, qualifier_context, scopes=scopes)
    if missing:
        return GateOutcome(False, REASON_QUESTION_MISSING_QUALIFIER,
                           "câu hỏi thiếu điều kiện mà tiêu đề/câu dẫn nêu: "
                           + ", ".join(missing)[:200])
    return GateOutcome(True)


def verify_proposal(conn: Any, tenant_id: str, sections: dict[int, dict[str, Any]],
                    proposal: Any, doc_scope_ids: Sequence[int] = ()) -> GateOutcome:
    """Conditions 1 + 1b for one generated FAQ — the publish path's single call. Spans are
    verified against the section text ONLY (a span copied from the lead-in or another
    section's heading is ``answer_not_verbatim``); the question is held to the R-2 context
    of :mod:`faq_gen_context` (the proposer's own builder). A curated HR Q&A row
    (``proposer='curated'``) is approved wording and skips 1b, as it skips the revise loop.
    Units the DOCUMENT applies to (``doc_scope_ids``) and their ancestors are carried by
    applicability, so only a unit OTHER than the document's own one is a qualifier."""
    from .faq_gen import PROPOSER_CURATED

    section = sections.get(int(proposal.section_ord)) or {}
    outcome = verify_spans(str(section.get("text") or ""), proposal.answer_spans)
    if not outcome.ok or getattr(proposal, "proposer", "") == PROPOSER_CURATED:
        return outcome
    return verify_in_context(conn, tenant_id, sections, proposal, doc_scope_ids)


def verify_in_context(conn: Any, tenant_id: str, sections: dict[int, dict[str, Any]],
                      proposal: Any, doc_scope_ids: Sequence[int] = ()) -> GateOutcome:
    """Condition 1b alone (R-3) — also what re-judges a human edit of a gate's "Đề xuất
    huỷ" (#2769, ``faq_gate_proposal.recheck``). No document title in the context (a
    title naming the business unit applies to every section)."""
    from .faq_gen_context import build_context, heading_lines, qualifier_context

    text = str((sections.get(int(proposal.section_ord)) or {}).get("text") or "")
    ctx = build_context(sections, int(proposal.section_ord))
    scopes = _qualifier_scopes(conn, tenant_id, doc_scope_ids)
    return verify_answer_quality(
        proposal.question, proposal.answer_spans,
        heading_lines=heading_lines(ctx, text, proposal.answer_spans),
        qualifier_context=qualifier_context(ctx, text, proposal.answer_spans, scopes=scopes),
        scopes=scopes)


def _qualifier_scopes(conn: Any, tenant_id: str, doc_scope_ids: Sequence[int]) -> list[Any]:
    """Visible scopes minus the document's own scopes and their ancestors (ADR-0068 tree)."""
    from services.runtime.ai.kb_scope import list_visible_scopes
    from services.runtime.ai.kb_scope_tree import ancestor_chain

    scopes = list_visible_scopes(conn, tenant_id)
    by_id = {s.id: s for s in scopes}
    own = {a for sid in doc_scope_ids or ()
           for a in (int(sid), *ancestor_chain(int(sid), by_id))}
    return [s for s in scopes if s.id not in own]


# ── condition 2: a fact's value is inside its evidence ──────────────────────


def _numeric(raw: str) -> Decimal | None:
    """Parse a declared numeric value the same way the verifier reads the quote."""
    text = _norm(raw).replace(" ", "")
    try:
        if _GROUPED.match(text):
            return Decimal(text.replace(".", ""))
        if _PLAIN.match(text):
            return Decimal(text.replace(",", "."))
    except InvalidOperation:
        return None
    return None


def verify_fact(section_text: str, *, value: str, unit: str | None, value_type: str,
                evidence_span: str) -> GateOutcome:
    """Condition 2 — value (+unit) grounded inside a verbatim evidence span."""
    from services.runtime.ai.eval.grounding import verify_span

    span = _norm(evidence_span)
    if not span:
        return GateOutcome(False, REASON_FACT_UNVERIFIED, "thiếu đoạn bằng chứng")
    field_type = _FIELD_TYPE.get(value_type)
    if field_type is None:
        return GateOutcome(False, REASON_FACT_UNVERIFIED,
                           f"kiểu giá trị không hỗ trợ: {value_type!r}")
    if field_type == "number":
        parsed = _numeric(value)
        if parsed is None:
            return GateOutcome(False, REASON_FACT_UNVERIFIED,
                               f"giá trị {value!r} không phải số")
        typed: Any = int(parsed) if parsed == parsed.to_integral_value() else float(parsed)
    else:
        typed = _norm(value)
    result = verify_span(section_text, typed, {"quote": evidence_span}, field_type)
    if result.get("status") != "verified":
        return GateOutcome(False, REASON_FACT_UNVERIFIED,
                           f"{result.get('reason') or 'không xác thực được'}: "
                           f"{str(value)[:60]} trong “{span[:100]}”")
    if unit and _norm(unit).casefold() not in span.casefold():
        return GateOutcome(False, REASON_FACT_UNVERIFIED,
                           f"đơn vị {unit!r} không có trong đoạn bằng chứng")
    return GateOutcome(True)


# ── condition 3: scope comes from the source config ─────────────────────────


def verify_scope(source_scope_ids: Sequence[int],
                 extracted_scope_ids: Sequence[int] | None) -> GateOutcome:
    """Condition 3 — an extracted scope must EQUAL the source's configured scope.

    ``extracted_scope_ids=None`` means nothing was extracted, so there is nothing to
    contradict (ADR-0055 §3.1: "phạm vi trích được (nếu có) khớp default_scope_ids").
    An empty source scope is a separate, harder failure: unlabelled content is never
    servable (R-17).
    """
    source = sorted({int(s) for s in source_scope_ids or []})
    if not source:
        return GateOutcome(False, REASON_NO_SCOPE,
                           "văn bản nguồn chưa khai phạm vi áp dụng")
    if extracted_scope_ids is None:
        return GateOutcome(True)
    extracted = sorted({int(s) for s in extracted_scope_ids})
    if extracted != source:
        return GateOutcome(
            False, REASON_SCOPE_MISMATCH,
            f"phạm vi trích được {extracted} khác cấu hình nguồn {source}")
    return GateOutcome(True)


# ── condition 5: the source document is live ────────────────────────────────


def verify_source_live(doc: dict[str, Any], *, today: Any = None) -> GateOutcome:
    """Condition 5 — document is ``ready`` and live.

    A lifecycle-managed document (``lifecycle_status`` set) is live iff processing is
    done AND its lifecycle is Chờ hiệu lực / Hiệu lực (:data:`LIVE_LIFECYCLE`): the
    dates are the lifecycle's job (``doc_lifecycle.apply_dates``), so a Chờ hiệu lực
    document keeps its FAQ and may be derived from. Legacy rows (NULL) keep the
    status + effective-window rule. SQL twin: ``faq_unservable.NOT_LIVE_SQL``.
    """
    from .business_date import business_today

    # No connection here ⇒ the default business zone (BR-08); callers holding a
    # connection pass the database's business date.
    day = today or business_today()
    status = str(doc.get("status") or "")
    if status != "ready":
        return GateOutcome(False, REASON_SOURCE_NOT_LIVE,
                           f"văn bản nguồn đang ở trạng thái {status!r}")
    lifecycle = doc.get("lifecycle_status")
    if lifecycle is not None:
        if lifecycle in LIVE_LIFECYCLE:
            return GateOutcome(True)
        return GateOutcome(False, REASON_SOURCE_NOT_LIVE,
                           f"văn bản nguồn ở trạng thái vòng đời {lifecycle!r}")
    eff_from, eff_to = doc.get("effective_from"), doc.get("effective_to")
    if eff_from is not None and eff_from > day:
        return GateOutcome(False, REASON_SOURCE_NOT_LIVE,
                           f"văn bản chưa có hiệu lực (từ {eff_from.isoformat()})")
    if eff_to is not None and eff_to < day:
        return GateOutcome(False, REASON_SOURCE_NOT_LIVE,
                           f"văn bản đã hết hiệu lực ({eff_to.isoformat()})")
    return GateOutcome(True)


# ── manual-edit guard (R-28) ────────────────────────────────────────────────


def verify_manual_claims(answer: str, section_text: str) -> GateOutcome:
    """Every number/date in a hand-written answer must exist in the source section.

    A human may rephrase; a human may not invent figures. Uses the SAME claim
    extractor as the T2 answer verifier (``extract_atomic_claims``) so the chat path
    and the edit screen cannot disagree about what counts as grounded.
    """
    from services.runtime.ai.eval.grounding import extract_atomic_claims

    body = _norm(answer)
    if not body:
        return GateOutcome(False, REASON_ANSWER_EMPTY, "đáp án rỗng")
    haystack = _norm(section_text)
    folded = haystack.casefold()
    for claim in extract_atomic_claims(body):
        token = claim.value
        if token.endswith("%"):
            number = token[:-1]
            if number in haystack and "%" in haystack:
                continue
        elif token.startswith("top-"):
            if token[4:] in haystack:
                continue
        elif token in haystack or token.casefold() in folded:
            continue
        return GateOutcome(
            False, REASON_CLAIM_NOT_IN_SOURCE,
            f"số/ngày “{token}” không có trong mục văn bản nguồn — không thể lưu")
    return GateOutcome(True)


# ── soft-delete guard (R-32) ─────────────────────────────────────────────────


#: Statuses a soft-delete may be applied to. Everything EXCEPT an already-deleted row:
#: a second delete is a no-op the caller should see as such, never a new journal line.
#: Deliberately a positive allow-list built from the live status set so a status added
#: later is deletable by construction, not forgotten.
def verify_deletable(status: str) -> "GateOutcome":
    """Condition for R-32 soft-delete: the row is not already ``deleted``.

    Pure — no DB, no mutation. Soft-delete keeps the row and its audit trail, so there
    is nothing to verify about the ANSWER (unlike publish): the only illegal case is
    deleting a row that is already gone, which would write a duplicate journal line for
    an act that did not happen. The transition owner (``faq_lifecycle.delete_faq``)
    reads this verdict before it flips the status.
    """
    from services.runtime.migrations.kb_faq_delete_wave4 import STATUS_DELETED

    if str(status or "") == STATUS_DELETED:
        return GateOutcome(False, REASON_MANUAL, "FAQ đã bị xoá trước đó")
    return GateOutcome(True, REASON_MANUAL)


# ── source loading ──────────────────────────────────────────────────────────


def load_document(conn: Any, tenant_id: str, document_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(_DOC_SQL, {"tenant": tenant_id, "doc": int(document_id)})
        row = cur.fetchone()
    return dict(row) if row else None


def load_sections(conn: Any, tenant_id: str, document_id: int,
                  content: str) -> dict[int, dict[str, Any]]:
    """``{section_ord: {id, section_path, content_hash, text}}`` for a document.

    ``kb_section`` stores the structural path + hash but NOT the text, so the text is
    recovered by re-running the deterministic splitter over ``kb_document.content``
    (the same redacted Markdown the rows were produced from). The stored
    ``content_hash`` is compared as a tripwire: a mismatch means the row and the
    content have diverged, and that section is skipped rather than verified against
    the wrong text.
    """
    from .structure import split_sections

    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, ord, section_path, content_hash FROM kb_section "
            f"WHERE document_id = %s AND tenant_id = %s AND {row_active('kb_section')} "
            "ORDER BY ord",
            (int(document_id), tenant_id))
        rows = {int(r["ord"]): dict(r) for r in cur.fetchall()}
    out: dict[int, dict[str, Any]] = {}
    for section in split_sections(content or ""):
        row = rows.get(int(section.ord))
        if row is None:
            continue
        if row.get("content_hash") and row["content_hash"] != section.content_hash:
            logger.warning(
                "kb_faq gate: section ord=%s of document %s has hash %s but the stored "
                "content splits to %s — skipped (cannot verify spans safely)",
                section.ord, document_id, row["content_hash"], section.content_hash)
            continue
        out[int(section.ord)] = {**row, "text": section.text}
    return out


__all__ = [
    "DECISION_DELETED", "DECISION_PUBLISHED", "DECISION_REJECTED", "DECISION_RESTORED",
    "DECISION_RETRACTED",
    "REASONS", "REASON_ANSWER_EMPTY", "REASON_ANSWER_HEADING_ONLY",
    "REASON_ANSWER_NOT_VERBATIM", "REASON_QUESTION_MISSING_QUALIFIER",
    "REASON_CLAIM_NOT_IN_SOURCE", "REASON_CONFLICT", "REASON_DUPLICATE",
    "REASON_FACT_UNVERIFIED", "REASON_FEEDBACK", "REASON_MANUAL", "REASON_NO_SCOPE",
    "REASON_OK", "REASON_SCOPE_MISMATCH", "REASON_SECTION_MISSING",
    "REASON_SOURCE_CHANGED", "REASON_SOURCE_NOT_LIVE", "REVISABLE_REASONS",
    "SUBJECT_FACT", "SUBJECT_FAQ", "GateOutcome", "GateReport", "load_document",
    "load_sections", "verify_deletable", "verify_fact", "verify_manual_claims",
    "verify_answer_quality", "verify_proposal", "verify_scope", "verify_source_live",
    "verify_spans",
]
