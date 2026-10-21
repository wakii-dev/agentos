"""Strip FAQ-sheet formatting artefacts at PUBLISH time (G3 of the
``kb-dialog-quality`` handoff; Harness **Validation**).

A T1 answer is served **verbatim** from ``kb_faq.answer_spans`` by
``kb_answer_router._answer_text``. When the source is an HR Q&A sheet, the span the
publish gate verified is the whole markdown field line, so employees were reading
the sheet's own scaffolding: ``- TRẢ LỜI: Bạn thực hiện trên máy tính, vào
https://dichvucong…`` / ``Chào Anh/Chị! Ngày nghỉ phép năm là 12 ngày…``

Root cause (handoff §13.3): :func:`faq_gen.qa_row_proposal` only recognises a
*curated* Q&A row (a section carrying BOTH "- Câu hỏi:" and "- Trả lời:") and strips
the labels itself. A section holding only the answer row falls through to the
LLM/mock proposer, whose span is the entire line — label, greeting and all. The gate
then correctly certifies it as verbatim, because it *is*.

**Facts are never rewritten.** Only a PREFIX or a SUFFIX is ever cut, so the result
is by construction a contiguous substring of its input — hence still a contiguous
extract of the source section, which is what R-24 condition 1 proves.
:func:`clean_faq_answer` asserts that invariant rather than trusting it.

The four removable classes and every pattern behind them live in
:mod:`.faq_clean_rules` (split out at the 500-LOC budget, §6.2) and are re-exported
here, so ``faq_clean.CLASS_LABEL`` / ``faq_clean.fold_label`` keep working for
``faq_publish``, ``faq_promote``, ``faq_gen`` and the tests. This module owns the
orchestration: which rules run where, the T1-demotion policy, the backfill, the CLI.

It deliberately does NOT fix the pronoun: "Bạn" inside a fact sentence cannot be
rewritten without breaking verbatimness. **R-2 (spec kb-golden-90): the finding is
OBSERVED, never enforced** (:func:`observe_tone`) — it increments
``agentos_kb_tone_violations_total`` and rides along in the gate journal's
``reason_code``, and that is all.

Until R-2 it set ``kb_faq.needs_review``, which ``kb_answer_router._FAQ_SQL`` filters
(``AND NOT f.needs_review``), so a verbatim-correct answer was withdrawn from T1 over
its wording: on the CI corpus 89 ``fptshop`` + 8 ``long_chau`` published rows carried
``needs_review_reason = 'tone_pronoun'`` and 7 golden turns were answered "not in the
knowledge base" while the approved answer sat in the table. That is the mistake
``kb_faq_sql`` already refuses to make for ``needs_dup_review`` (R-11: a review flag
invites HR to look, it does not withdraw a correct answer), and it contradicts
rules.md §4.7, where tone lint is observe-only by construction — tone is a persona
concern (the T2 composer re-voices the same source), correctness is the verifier's.
Flags already in the table are cleared ONCE by :mod:`.faq_tone_unflag`.

The ``python -m services.runtime.knowledge.faq_clean`` CLI backfills rows published
before this gate existed (``--dry-run`` / ``--apply``), following
:mod:`services.runtime.knowledge.fact_normalize`.
"""
from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import dataclass, field, replace
from typing import Any, Sequence

from .faq_clean_rules import (
    ALL_RULES,
    ANSWER_LABELS,
    CLASS_LABEL,
    CLASS_LEADIN,
    CLASS_SALUTATION,
    CLASS_SIGNOFF,
    LEADING_RULES,
    LEADIN_MARKERS,
    LEADIN_SELF_REFS,
    MAX_PASSES,
    MAX_SALUTATION_WORDS,
    MAX_SIGNOFF_WORDS,
    SALUTATION_ADDRESSEES,
    SIGNOFF_MARKERS,
    TRAILING_RULES,
    fold_label,
    removed_kind,
    salutation_span,
)

logger = logging.getLogger(__name__)

#: Journal ``reason_code`` for an answer that still addresses the reader with a banned
#: pronoun. It is an OBSERVATION (R-2): it names the finding in ``kb_gate_log`` so a KB
#: admin can see it, and is NEVER written to the serving-blocking ``needs_review``
#: column. A fixed constant — it reaches a Prometheus label through
#: ``faq_store.log_gate`` and must never carry free text (R-10 cardinality).
REASON_TONE_PRONOUN = "tone_pronoun"

#: Every ``needs_review_reason`` that is a TONE finding, i.e. one that must never keep
#: an answer out of T1. The one vocabulary :mod:`.faq_tone_unflag` clears and the one
#: place a future tone reason gets added.
TONE_REASONS: frozenset[str] = frozenset({REASON_TONE_PRONOUN})


@dataclass(frozen=True)
class CleanResult:
    """Outcome of cleaning one text. ``removed`` items are ``"<class>:<text>"``."""

    text: str
    removed: tuple[str, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(self.removed)

    def kinds(self) -> list[str]:
        return sorted({removed_kind(item) for item in self.removed})


def _apply_first(rules: Sequence[tuple[str, Any]], body: str, *,
                 allow_empty: bool = False) -> tuple[str, str, str | None]:
    """First rule in ``rules`` that removes something → ``(class, body, cut)``.

    ``("", body, None)`` when none matches. One place decides "try the rules in
    order, stop at the first hit", so the whole-answer pass and the per-span pass
    can never apply the same rule tuple differently.
    """
    for klass, strip in rules:
        out, cut = strip(body, allow_empty=allow_empty)
        if cut is not None:
            return klass, out, cut
    return "", body, None


def clean_faq_answer(text: str) -> CleanResult:
    """Strip sheet scaffolding from ``text``; the body is never rewritten.

    Pure and deterministic (no I/O, model or clock). Only a prefix/suffix is ever
    cut, so the result is a contiguous substring of ``text`` — asserted here with a
    ``ValueError`` (fail-loud, §0), because a silent contiguity break would let
    non-verbatim prose reach a reader under a gate claiming exact extracts (R-24).
    """
    original = str(text or "")
    body = original.strip()
    removed: list[str] = []
    for _ in range(MAX_PASSES):
        klass, body, cut = _apply_first(ALL_RULES, body)
        if cut is None:
            break
        removed.append(f"{klass}:{cut}")
    body = body.strip()
    if body and body not in original:
        raise ValueError(
            "faq_clean: kết quả không còn là đoạn trích liền của bản gốc "
            f"(đã bỏ {[removed_kind(r) for r in removed]}) — không thể dùng")
    if not body:
        return CleanResult(original.strip(), ())
    return CleanResult(body, tuple(removed))


def clean_answer_spans(spans: Sequence[Any]) -> tuple[list[str], list[str]]:
    """Clean a span LIST the way it is served: leading rules on the first span,
    trailing rules on the last. Returns ``(cleaned_spans, removed)``.

    ``_answer_text`` joins spans with newlines, so an artefact only ever sits at the
    head of the first or the tail of the last; cleaning each span in isolation would
    strip a mid-answer line that merely looks like a sign-off. Emptied spans are
    dropped, never all of them.
    """
    texts = [str(s).strip() for s in (spans or []) if str(s).strip()]
    if not texts:
        return [], []
    removed: list[str] = []
    # Leading artefacts: walk forward while a span is consumed entirely by one.
    while texts:
        klass, body, cut = _apply_first(LEADING_RULES, texts[0],
                                        allow_empty=len(texts) > 1)
        if cut is None:
            break
        removed.append(f"{klass}:{cut}")
        if body.strip():
            texts[0] = body.strip()
        else:
            texts.pop(0)
    if not texts:
        # Cleaning would empty the answer — keep the original rather than serve nothing.
        return [str(s).strip() for s in spans if str(s).strip()], []
    # Trailing artefacts: only the last span can carry a sign-off. A span that is
    # NOTHING but a sign-off is dropped, but only while another span remains.
    for _ in range(MAX_PASSES):
        klass, tail, cut = _apply_first(TRAILING_RULES, texts[-1],
                                        allow_empty=len(texts) > 1)
        if cut is None:
            break
        removed.append(f"{klass}:{cut}")
        if tail.strip():
            texts[-1] = tail.strip()
        else:
            texts.pop()
            if not texts:
                break
    return texts, removed


def clean_proposal(proposal: Any) -> Any:
    """A ``faq_gen.FaqProposal`` with scaffolding stripped from its answer spans.

    Returned unchanged when nothing was removed (the gate sees the identical object
    on the common path) and also when the spans clean to nothing, so such a proposal
    still fails ``faq_gate.verify_spans`` (fail-loud).
    """
    spans, removed = clean_answer_spans(getattr(proposal, "answer_spans", ()))
    if not removed or not spans:
        return proposal
    logger.info("faq_clean: stripped %s from a proposal for %r",
                [removed_kind(r) for r in removed],
                str(getattr(proposal, "question", ""))[:80])
    return replace(proposal, answer_spans=tuple(spans))


def pronoun_issues(text: str) -> list[str]:
    """Hard ``wrong_pronoun`` tone issues left in ``text`` (reuses the ONE linter).

    Delegates to the deterministic persona linter :func:`kb_tone.lint` (R-32) and
    keeps ONLY the pronoun class: officialese is excluded on purpose, since a policy
    quote legitimately reads like a circular and demoting every such FAQ would
    empty T1.
    """
    from services.runtime.ai import kb_tone

    return [issue for issue in kb_tone.lint(text)
            if kb_tone.issue_kind(issue) == kb_tone.KIND_WRONG_PRONOUN]


def observe_tone(text: str, *, faq_id: int | None = None) -> list[str]:
    """RECORD the tone findings of a published answer — never act on them (R-2).

    The ONE place a publish-time tone finding is registered, so "observe, do not
    enforce" cannot be re-decided per call site. Returns the issues (``[]`` = clean) for
    the caller's journal entry; the only side effects are the counter and a log line.

    Reuses the existing persona series ``agentos_kb_tone_violations_total{kind}``
    (:data:`services.runtime.ai.kb_tone.TONE_VIOLATIONS`) rather than minting a second
    one: it already means "the voice slipped on an answer we served", which is exactly
    what this is — the serve-time half of it is :func:`kb_tone.post_check`, equally
    observe-only. ``kind`` is the bounded label, never the offending text (R-10).
    """
    from services.runtime.ai import kb_tone

    issues = pronoun_issues(text)
    for issue in issues:
        kb_tone.TONE_VIOLATIONS.labels(kind=kb_tone.issue_kind(issue)).inc()
    if issues:
        logger.info("faq_clean: tone finding %s on faq %s — observed, the answer "
                    "stays servable (R-2)", ",".join(issues), faq_id or "new")
    return issues


# ── backfill (rows published before this gate existed) ───────────────────────


@dataclass
class FaqCleanReport:
    """What one backfill run did (or would do) for one tenant."""

    tenant: str
    applied: bool
    scanned: int = 0
    cleaned: int = 0
    #: Rows whose cleaned body still carries a banned pronoun. An OBSERVATION (R-2):
    #: no row is pulled from T1 for it, which is why there is no "demoted" counter.
    tone_observed: int = 0
    by_class: dict[str, int] = field(default_factory=dict)
    samples: list[dict[str, str]] = field(default_factory=list)

    def note(self, kinds: Sequence[str]) -> None:
        for kind in sorted(set(kinds)):
            self.by_class[kind] = self.by_class.get(kind, 0) + 1

    def as_dict(self) -> dict[str, Any]:
        return {"tenant": self.tenant, "applied": self.applied,
                "scanned": self.scanned, "cleaned": self.cleaned,
                "tone_observed": self.tone_observed,
                "by_class": dict(self.by_class), "samples": self.samples[:10]}


def _row_spans(raw: Any) -> list[str]:
    """``kb_faq.answer_spans`` (JSONB array of strings or ``{"text"/"quote": …}``)
    read exactly the way ``kb_answer_router._answer_text`` reads it."""
    out: list[str] = []
    if isinstance(raw, (list, tuple)):
        for span in raw:
            if isinstance(span, str) and span.strip():
                out.append(span.strip())
            elif isinstance(span, dict):
                text = str(span.get("text") or span.get("quote") or "").strip()
                if text:
                    out.append(text)
    return out


def clean_published_faqs(conn: Any, tenant_id: str, *, apply: bool = False,
                         status: str = "published") -> FaqCleanReport:
    """Clean every ``status`` FAQ of one tenant. Idempotent — a second run reports
    0 cleaned. Caller commits (``apply`` only writes inside the given conn)."""
    from . import faq_store

    report = FaqCleanReport(tenant=tenant_id, applied=apply)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, answer, answer_spans, needs_review, needs_review_reason "
            "FROM kb_faq WHERE tenant_id = %s AND status = %s ORDER BY id",
            (tenant_id, status))
        rows = [dict(r) for r in cur.fetchall()]
    for row in rows:
        report.scanned += 1
        faq_id = int(row["id"])
        spans = _row_spans(row.get("answer_spans"))
        if spans:
            cleaned_spans, removed = clean_answer_spans(spans)
            answer = "\n".join(cleaned_spans)
        else:
            result = clean_faq_answer(str(row.get("answer") or ""))
            cleaned_spans, removed = [], list(result.removed)
            answer = result.text
        body_changed = bool(removed) and answer != str(row.get("answer") or "").strip()
        if observe_tone(answer, faq_id=faq_id):
            report.tone_observed += 1
        # R-2: this pass NEVER touches ``needs_review``. It used to set/clear the flag
        # for its own tone reason; the flag now means "do not serve this" only, and the
        # one-shot ``faq_tone_unflag`` owns clearing the legacy tone values. A
        # ``source_changed`` / manual flag was never ours either (ADR-0055 §6b).
        if not body_changed:
            continue
        report.cleaned += 1
        report.note([removed_kind(r) for r in removed])
        if len(report.samples) < 10:
            report.samples.append({
                "id": str(faq_id), "removed": ", ".join(removed)[:200],
                "after": answer[:160],
            })
        if not apply:
            continue
        faq_store.add_revision(conn, tenant_id, faq_id, note="faq_clean backfill",
                               edited_by="faq_clean")
        fields: dict[str, Any] = {"bump_revision": True, "answer": answer}
        if cleaned_spans:
            fields["answer_spans"] = cleaned_spans
        faq_store.update_faq(conn, tenant_id, faq_id, **fields)
    logger.info("faq_clean tenant=%s %s", tenant_id, report.as_dict())
    return report


# ── CLI ──────────────────────────────────────────────────────────────────────


def _tenants(conn: Any) -> list[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT tenant_id FROM kb_faq ORDER BY 1")
        return [str(r["tenant_id"] if isinstance(r, dict) else r[0])
                for r in cur.fetchall()]


def _resolve_dsn(cli_dsn: str | None) -> str:
    if cli_dsn:
        return cli_dsn
    # Route through the ONE config accessor (no scattered env reads, code-health §6.3).
    from services.api.config import get_db_url

    dsn = get_db_url()
    if not dsn:
        raise SystemExit("faq_clean: no DSN (pass --dsn or set AGENTOS_DB_URL)")
    return dsn


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="faq_clean", description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True,
                      help="report only, write nothing (default)")
    mode.add_argument("--apply", action="store_true",
                      help="strip the artefacts (a tone finding is only observed, R-2)")
    parser.add_argument("--tenant", help="limit to one tenant (default: all in kb_faq)")
    parser.add_argument("--status", default="published",
                        help="FAQ status to clean (default: published)")
    parser.add_argument("--dsn", help="Postgres DSN (default: AGENTOS_DB_URL)")
    args = parser.parse_args(argv)
    apply = bool(args.apply)

    import json

    import psycopg
    from psycopg.rows import dict_row

    out: dict[str, Any] = {"mode": "apply" if apply else "dry-run", "clean": []}
    with psycopg.connect(_resolve_dsn(args.dsn), row_factory=dict_row) as conn:
        tenants = [args.tenant] if args.tenant else _tenants(conn)
        for tenant in tenants:
            out["clean"].append(clean_published_faqs(
                conn, tenant, apply=apply, status=args.status).as_dict())
        if apply:
            conn.commit()
        else:
            conn.rollback()
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


__all__ = [
    "ANSWER_LABELS", "CLASS_LABEL", "CLASS_LEADIN", "CLASS_SALUTATION",
    "CLASS_SIGNOFF", "LEADIN_MARKERS", "LEADIN_SELF_REFS", "MAX_SALUTATION_WORDS",
    "MAX_SIGNOFF_WORDS", "REASON_TONE_PRONOUN", "SALUTATION_ADDRESSEES",
    "SIGNOFF_MARKERS", "TONE_REASONS", "CleanResult", "FaqCleanReport",
    "clean_answer_spans", "clean_faq_answer", "clean_proposal",
    "clean_published_faqs", "fold_label", "main", "observe_tone", "pronoun_issues",
    "removed_kind", "salutation_span",
]


if __name__ == "__main__":
    raise SystemExit(main())
