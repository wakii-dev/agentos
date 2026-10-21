"""Propose FAQ + structured facts from document sections (spec R-24, T-17; ADR-0055).

This module only ever **proposes**. Nothing here decides what gets published — that
is :mod:`services.runtime.knowledge.faq_gate`, which is deterministic. The split is
the whole point of the design (rules.md §0): reliability comes from the gate,
not from making the model behave, so a weaker model costs us *recall*, never
*correctness*.

Two interchangeable proposers behind one shape:

* **LLM** (``model_tier='light'`` resolved from the ``kb_derive`` feature entry in
  ``llm_service._FEATURE_TIER``, per-tenant overridable — never a hardcoded model,
  R-16) through :func:`services.runtime.ai.gateway.call_tool`, so the section text is
  redacted + injection-defended + cost-audited exactly like every other LLM call in
  the repo. Forced-tool output, one call per section.
* **mock** — fully deterministic, no network: one FAQ per section built from the
  section heading + its first sentence, plus a fact when the first sentence contains
  exactly one number. Selected by ``config.llm_mock_enabled`` (``LLM_MOCK=1``) or an
  explicit ``mock=True``, so the E2E path (upload → ready → FAQ published → T1 hit)
  runs end to end in CI and on a cluster with no model configured.

The answer of a generated FAQ is a **list of spans**, never prose: the gate requires
each span to appear verbatim in the section (condition 1), and the serving layer
(``kb_answer_router._answer_text``) joins those spans. A question, by contrast, is
free text — it is only ever a search key (R-24), never shown as an assertion.

Coverage (spec kb-harness-hardening R-12): the prompt carries the aspect checklist of
:mod:`faq_aspects` (data) so a section yields a question per aspect it STATES; the
per-section cap is configuration (``config_tunables.get_kb_faq_max_per_section``); and a
span the gate refuses for a fixable reason is re-asked (:mod:`faq_revise`) instead of
dropped. All three move RECALL only — the gate still decides what may be published.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field, replace
from typing import Any, Sequence

from . import faq_aspects

logger = logging.getLogger(__name__)

#: LLM feature key. Its routing tier lives in ``llm_service._FEATURE_TIER``
#: (``light``) and is overridable per tenant via ``llm.feature_tier.kb_derive``.
FEATURE = "kb_derive"

PROPOSER_LLM = "llm"
PROPOSER_MOCK = "mock"
#: A curated HR Q&A row (:func:`qa_row_proposal`) — a third proposer, deterministic and
#: free, whose wording is the one HR approved. Recorded on the PROPOSAL (not just on the
#: run) because one LLM run carries both kinds, and only an ``llm`` proposal may ever be
#: re-asked (:mod:`faq_revise`): "fixing" an approved answer cell would lose it.
PROPOSER_CURATED = "curated"

#: Section text longer than this is truncated before the LLM call. The gate verifies
#: spans against the FULL section text, so truncation can only cost recall.
MAX_SECTION_CHARS = 6000

#: FAQ / fact proposals accepted per section. A runaway model must not be able to
#: inflate one document into thousands of rows. The FAQ half is configuration since
#: R-12 (``config_tunables.get_kb_faq_max_per_section``) because the aspect checklist
#: legitimately asks a dense article for more than the historical 5; facts keep the
#: literal (no requirement asked for a knob, and §13.1 forbids inventing one).
MAX_FACTS_PER_SECTION = 5
#: Ways-of-asking per FAQ (R-11 #8). The band is 3–5: fewer than three leaves the
#: abbreviation / no-diacritics families unrepresented, and the ceiling bounds what
#: one section can push into the question index. ``paraphrases`` are search keys the
#: gate does NOT verify (only ``answer_spans`` are), so widening this band can cost
#: recall precision — never answer correctness.
MIN_PARAPHRASES = 3
MAX_PARAPHRASES = 5

_VALUE_TYPES = ("number", "date", "duration", "money", "text")

_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+|\n")
_NUMBER_RE = re.compile(r"(?<![\w-])\d{1,3}(?:\.\d{3})+|(?<![\w-])\d+(?:[.,]\d+)?")
_SLUG_STRIP = re.compile(r"[^a-z0-9]+")

_SYSTEM_PROMPT = (
    "You extract question/answer pairs and structured facts from ONE section of a "
    "Vietnamese internal policy document.\n"
    "HARD RULES — output violating them is discarded by a deterministic verifier:\n"
    "1. Every string in `answer_spans` MUST be copied CHARACTER-FOR-CHARACTER from "
    "the section text. Never summarise, never rephrase, never fix typos, never "
    "translate. If no span answers the question, omit the FAQ.\n"
    "2. `question` and `paraphrases` are search keys written by you in Vietnamese; "
    "they are never shown as statements.\n"
    f"2b. Give EVERY faq {MIN_PARAPHRASES}–{MAX_PARAPHRASES} `paraphrases`: other "
    "ways a Vietnamese employee would ASK the same thing — everyday spoken phrasing, "
    "common abbreviations ('bn' = bao nhiêu, 'nv' = nhân viên, 'ko' = không), and at "
    "least one with NO diacritics ('nghi phep nam bao nhieu ngay'). Same meaning "
    "only: never add a condition, number, date or audience the question did not "
    "have. Being search keys, they are NOT verified against the section — so a "
    "paraphrase must never carry a claim.\n"
    "3. A fact's `value` (and `unit`, when present) MUST appear inside its "
    "`evidence_span`, and `evidence_span` MUST be copied verbatim from the section.\n"
    "4. Propose nothing the section does not state. Fewer, certain items beat many "
    "uncertain ones.\n"
    # R-12: ASK for a question per aspect the section states. The checklist is DATA
    # (``faq_aspects.ASPECTS``) rendered here, so adding an aspect never touches this
    # module. Rule 4 still outranks it (an aspect the section is silent about must not
    # be invented), and the order is kept because the per-section cap truncates the
    # model's list from the end.
    "5. COVERAGE — for EVERY aspect below that the section ACTUALLY states, propose one "
    "faq asking about that aspect, in the order listed. Skip, silently, every aspect the "
    "section does not state: rule 4 wins over this rule. One aspect may need several "
    "faqs, and one faq may answer several aspects — the list is what to LOOK for, not a "
    "quota.\n"
    f"{faq_aspects.checklist_block()}\n"
    "Text fields in Vietnamese."
)

_PROPOSE_TOOL: dict[str, Any] = {
    "name": "propose_kb_knowledge",
    "description": "Submit FAQ pairs and structured facts extracted from the section",
    "input_schema": {
        "type": "object",
        "required": ["faqs"],
        "properties": {
            "faqs": {
                "type": "array",
                "description": "Question/answer pairs; answers are verbatim spans only",
                "items": {
                    "type": "object",
                    "required": ["question", "answer_spans"],
                    "properties": {
                        "question": {"type": "string"},
                        # R-11 #8: asked for in the schema AND the system prompt, but
                        # deliberately NOT in `required` — a model that omits them
                        # must still yield its (verified) FAQ, because a row with no
                        # paraphrase answers, while a dropped tool call answers
                        # nothing.
                        "paraphrases": {
                            "type": "array",
                            "minItems": MIN_PARAPHRASES, "maxItems": MAX_PARAPHRASES,
                            "description": (
                                "3–5 other ways to ASK the same question: everyday "
                                "spoken phrasing, common Vietnamese abbreviations, "
                                "and at least one with no diacritics"
                            ),
                            "items": {"type": "string"},
                        },
                        "answer_spans": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
            "facts": {
                "type": "array",
                "description": "Structured values with verbatim evidence",
                "items": {
                    "type": "object",
                    "required": ["attribute", "value", "value_type", "evidence_span"],
                    "properties": {
                        "attribute": {"type": "string"},
                        "value": {"type": "string"},
                        "unit": {"type": "string"},
                        "value_type": {"type": "string", "enum": list(_VALUE_TYPES)},
                        "evidence_span": {"type": "string"},
                    },
                },
            },
        },
    },
}


@dataclass(frozen=True)
class FaqProposal:
    """A candidate FAQ. ``answer_spans`` are claimed-verbatim extracts (unverified).

    ``proposer`` records WHO proposed this one — ``llm`` / ``mock`` / ``curated`` (or ``""``
    for a hand-built proposal, e.g. a test fixture). It gates the R-12 revise loop, which
    may only re-ask the model about its OWN output; the default is the closed answer "do
    not re-ask", so a new construction site cannot opt into revision by forgetting it.
    """

    section_ord: int
    question: str
    answer_spans: tuple[str, ...]
    paraphrases: tuple[str, ...] = ()
    proposer: str = ""


@dataclass(frozen=True)
class FactProposal:
    """A candidate structured fact (``kb_fact`` row shape), unverified."""

    section_ord: int
    attribute: str
    value: str
    value_type: str
    evidence_span: str
    unit: str | None = None


@dataclass(frozen=True)
class DerivedProposals:
    faqs: tuple[FaqProposal, ...] = ()
    facts: tuple[FactProposal, ...] = ()
    proposer: str = PROPOSER_MOCK
    errors: tuple[str, ...] = field(default=())


def _slug(text: str) -> str:
    """ASCII slug of a Vietnamese heading — the deterministic mock attribute key."""
    folded = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    ascii_only = "".join(c for c in folded if unicodedata.category(c) != "Mn")
    return _SLUG_STRIP.sub("_", ascii_only.casefold()).strip("_")[:60] or "gia_tri"


def _leaf(section_path: str) -> str:
    from .structure import PATH_SEPARATOR

    parts = [p.strip() for p in (section_path or "").split(PATH_SEPARATOR) if p.strip()]
    return parts[-1] if parts else ""


def first_sentence(text: str) -> str:
    """First sentence of ``text``, verbatim (no normalisation) — the mock answer."""
    body = (text or "").strip()
    if not body:
        return ""
    head = _SENTENCE_END.split(body, maxsplit=1)[0].strip()
    return head or body[:280].strip()


def section_body(text: str, leaf: str) -> str:
    """``text`` without its leading heading line.

    ``split_sections`` keeps the heading INSIDE the section text ("Điều 5. Nghỉ phép
    hằng năm\\nNhân viên được nghỉ 12 ngày…"), so a naive "first sentence" is the
    heading — which answers nothing and, worse, is identical across two documents
    whose bodies disagree (it would hide a real contradiction from the gate).
    """
    lines = (text or "").splitlines()
    if not lines:
        return ""
    head = lines[0].strip()
    folded_leaf = (leaf or "").strip().casefold()
    if folded_leaf and head.casefold().startswith(folded_leaf):
        rest = "\n".join(lines[1:]).strip()
        if rest:
            return rest
    return (text or "").strip()


def _mock_section(section: Any) -> tuple[list[FaqProposal], list[FactProposal]]:
    """One FAQ (heading + first body sentence) and at most one fact, deterministically."""
    leaf = _leaf(getattr(section, "section_path", ""))
    sentence = first_sentence(section_body(getattr(section, "text", ""), leaf))
    if not sentence:
        return [], []
    label = leaf or "Nội dung"
    question = f"{label} quy định thế nào?"
    faq = FaqProposal(
        section_ord=int(getattr(section, "ord", 0)), question=question,
        answer_spans=(sentence,), paraphrases=(leaf,) if leaf else (),
        proposer=PROPOSER_MOCK,
    )
    numbers = _NUMBER_RE.findall(sentence)
    facts: list[FactProposal] = []
    if len(numbers) == 1:
        facts.append(FactProposal(
            section_ord=int(getattr(section, "ord", 0)), attribute=_slug(label),
            value=numbers[0], value_type="number", evidence_span=sentence,
        ))
    return [faq], facts


#: "- <label>: <value>" — the row shape :mod:`sheet_markdown` renders a table row in.
_FIELD_LINE = re.compile(r"^-\s+(?P<label>[^:\n]{1,120}):\s+(?P<value>.+)$", re.MULTILINE)


def _fold_label(label: str) -> str:
    """Diacritic-free label form — delegates to the canonical
    :func:`faq_clean.fold_label` so the sheet-row RECOGNISER here and the
    publish-time label STRIPPER can never disagree about what a label is (§6.4)."""
    from .faq_clean import fold_label

    return fold_label(label)


def qa_row_proposal(section: Any) -> FaqProposal | None:
    """A section that IS a curated Q&A row ("- Câu hỏi: …" + "- Trả lời: …").

    HR publishes vetted Q&A sheets; asking a model to re-derive them would only lose
    the approved wording (and is capped by ``max_sections``). The question becomes
    the search key and the answer cell the verbatim span — so the publish gate still
    verifies it against the section like any other proposal. Columns are recognised
    by label ("câu hỏi" / "trả lời", diacritic-insensitive; dated variants such as
    "TRẢ LỜI (cập nhật 30/09/2026)" included); the LAST answer column wins because
    sheets append newer answers to the right.

    The row is tagged :data:`PROPOSER_CURATED`: it is HR's approved wording, so the R-12
    revise loop must never ask a model to "correct" it — a span the gate refuses here means
    the SHEET and the stored section disagree, which is a source problem for a human.
    """
    text = str(getattr(section, "text", "") or "")
    question, answer = "", ""
    for m in _FIELD_LINE.finditer(text):
        label = _fold_label(m.group("label"))
        value = m.group("value").strip()
        if label.startswith("cau hoi") and not question:
            question = value
        elif label.startswith("tra loi") or "tra loi" in label:
            answer = value
    if len(question) < 5 or len(answer) < 2:
        return None
    return FaqProposal(section_ord=int(getattr(section, "ord", 0)), question=question,
                       answer_spans=(answer,), proposer=PROPOSER_CURATED)


def _coerce_faqs(raw: Any, section_ord: int) -> list[FaqProposal]:
    from ..kb_settings_store import effective  # DB override → env seed (R-23)

    out: list[FaqProposal] = []
    # Truncates from the END, which is why the prompt asks for the aspects in
    # ``faq_aspects.ASPECTS`` order: an over-long list loses its least-central items.
    for item in (raw or [])[:int(effective("kb.faq.max_per_section"))]:
        if not isinstance(item, dict):
            continue
        question = str(item.get("question") or "").strip()
        spans = tuple(
            s.strip() for s in (item.get("answer_spans") or [])
            if isinstance(s, str) and s.strip()
        )
        if not question or not spans:
            continue
        paraphrases = tuple(
            p.strip() for p in (item.get("paraphrases") or [])[:MAX_PARAPHRASES]
            if isinstance(p, str) and p.strip() and p.strip() != question
        )
        out.append(FaqProposal(section_ord=section_ord, question=question[:1000],
                               answer_spans=spans, paraphrases=paraphrases,
                               proposer=PROPOSER_LLM))
    return out


def _coerce_facts(raw: Any, section_ord: int) -> list[FactProposal]:
    out: list[FactProposal] = []
    for item in (raw or [])[:MAX_FACTS_PER_SECTION]:
        if not isinstance(item, dict):
            continue
        attribute = str(item.get("attribute") or "").strip()
        value = str(item.get("value") or "").strip()
        span = str(item.get("evidence_span") or "").strip()
        value_type = str(item.get("value_type") or "").strip()
        if not (attribute and value and span) or value_type not in _VALUE_TYPES:
            continue
        unit = str(item.get("unit") or "").strip() or None
        out.append(FactProposal(
            section_ord=section_ord, attribute=_slug(attribute), value=value[:200],
            value_type=value_type, evidence_span=span, unit=unit,
        ))
    return out


def _llm_section(section: Any, *, tenant_id: str) -> tuple[list[FaqProposal], list[FactProposal]]:
    """One forced-tool call for one section, through the redacting gateway."""
    from services.runtime.ai.gateway import call_tool, capture_spec_policy
    from services.runtime.ai.llm_service import LLMService

    section_ord = int(getattr(section, "ord", 0))
    outcome = call_tool(
        LLMService(),
        feature=FEATURE,
        system_prompt=_SYSTEM_PROMPT,
        payload={
            "section_path": str(getattr(section, "section_path", "")),
            "section_text": str(getattr(section, "text", ""))[:MAX_SECTION_CHARS],
        },
        tool=_PROPOSE_TOOL,
        policy=capture_spec_policy(),
        tenant_id=tenant_id,
    )
    data = outcome.data or {}
    # A masked sentinel the gateway could not restore would otherwise be published as
    # part of a "verbatim" span — fail closed on the whole section.
    if outcome.leftover_tokens():
        logger.warning("kb_derive: %d unrestored redaction tokens for section %s — dropped",
                       len(outcome.leftover_tokens()), section_ord)
        return [], []
    faqs = [_with_full_sentences(f, str(getattr(section, "text", "") or ""))
            for f in _coerce_faqs(data.get("faqs"), section_ord)]
    return faqs, _coerce_facts(data.get("facts"), section_ord)


#: Sentence/line boundaries used to widen a span. A list item / table row line is
#: its own unit, so a newline is a boundary too.
_BOUNDARY = re.compile(r"(?<=[.!?…;])\s+|\n+")


def expand_to_sentence(span: str, text: str) -> str:
    """The full sentence (or line) of ``text`` that contains ``span`` — verbatim.

    A model asked for "the shortest span that answers" returns "1 ngày": correct
    and verbatim, but served alone at T1 it says nothing about WHAT is 1 day.
    Widening to the enclosing sentence keeps condition 1 of the gate (still a
    substring of the section) and restores the subject. Unchanged when the span is
    not found or already spans several sentences.
    """
    if not span or not text:
        return span
    at = text.find(span)
    if at < 0:
        return span
    start, end = 0, len(text)
    for m in _BOUNDARY.finditer(text):
        if m.end() <= at:
            start = m.end()
        elif m.start() >= at + len(span):
            end = m.start()
            break
    widened = text[start:end].strip()
    if not widened or len(widened) > MAX_WIDENED_CHARS:
        return span
    return widened if span in widened else span


#: Never widen into a wall of text (a whole un-punctuated table dump).
MAX_WIDENED_CHARS = 600


def _with_full_sentences(faq: FaqProposal, text: str) -> FaqProposal:
    spans: list[str] = []
    for span in faq.answer_spans:
        wide = expand_to_sentence(span, text)
        if wide not in spans:
            spans.append(wide)
    # ``replace`` rather than a fresh FaqProposal: widening must carry EVERY other field
    # (``paraphrases``, ``proposer``) forward, and a re-construction silently drops any
    # field added later — which is how a revise-eligibility tag would get lost.
    return replace(faq, answer_spans=tuple(spans))


def propose_for_sections(
    sections: Sequence[Any], *, tenant_id: str, mock: bool | None = None,
    max_sections: int | None = None,
) -> DerivedProposals:
    """Propose FAQ + facts for ``sections`` (``knowledge.structure.Section`` shape).

    Never raises for a single bad section: an LLM fault is recorded in ``errors`` and
    the remaining sections still produce proposals, because a half-derived document is
    strictly better than none (the gate protects correctness either way).
    """
    from services.api.config import llm_mock_enabled

    from . import metrics as _m

    use_mock = llm_mock_enabled(mock)
    limit = max_sections if max_sections and max_sections > 0 else len(sections)
    faqs: list[FaqProposal] = []
    facts: list[FactProposal] = []
    errors: list[str] = []
    proposer = PROPOSER_MOCK if use_mock else PROPOSER_LLM

    # Curated Q&A rows first: deterministic, free, and NOT subject to the per-document
    # LLM section cap (a 900-row sheet would otherwise be 95% uncovered).
    remaining = []
    for section in sections:
        row = qa_row_proposal(section)
        if row is not None:
            faqs.append(row)
        else:
            remaining.append(section)

    for section in remaining[:limit]:
        try:
            with _m.measure_derive(proposer):
                got_faqs, got_facts = (
                    _mock_section(section) if use_mock
                    else _llm_section(section, tenant_id=tenant_id)
                )
        except (RuntimeError, ValueError, TimeoutError, OSError) as exc:
            # LLMUnavailableError / BreakerOpenError are RuntimeError subclasses;
            # anything unexpected still propagates (no bare `except Exception`).
            errors.append(f"{type(exc).__name__}: {exc}"[:200])
            logger.warning("kb_derive: section %s failed (%s)",
                           getattr(section, "ord", "?"), type(exc).__name__)
            continue
        if not got_faqs and not got_facts:  # TD-0287: a silent zero is now visible
            _m.DERIVE_EMPTY_SECTIONS.labels(proposer=proposer).inc()
            logger.info("kb_derive: section %s returned 0 proposals",
                        getattr(section, "ord", "?"))
        faqs.extend(got_faqs)
        facts.extend(got_facts)

    return DerivedProposals(faqs=tuple(faqs), facts=tuple(facts), proposer=proposer,
                            errors=tuple(errors))


__all__ = [
    "FEATURE", "MAX_PARAPHRASES", "MIN_PARAPHRASES", "expand_to_sentence",
    "qa_row_proposal", "MAX_SECTION_CHARS", "PROPOSER_CURATED", "PROPOSER_LLM",
    "PROPOSER_MOCK", "DerivedProposals", "FactProposal", "FaqProposal",
    "first_sentence", "propose_for_sections", "section_body",
]
