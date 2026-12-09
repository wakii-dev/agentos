"""A case named by a TABLE ROW — the :mod:`kb_branch` rule for cases a heading does
not carry (GitLab #2889; spec ``docs/specs/kb-faq-generation-coverage.html``).

CI 2026-12-09, 3/3: "CBQL hỗ trợ mỗi lần sinh con" was ANSWERED "Công ty hỗ trợ nhân
viên nữ 3.200.000 đồng…" from another document, while the admitted pool held the
row ``| CBQL | 5.000.000 đồng |``. :func:`kb_branch.named_branch` reads a case off the
candidates' HEADINGS; "CBQL" is a row key inside a passage, so no case was named,
the pool was not narrowed (R-1) and the subject check (R-3) never ran. Every figure
was in a cited passage — the answer was grounded, in the wrong audience.

The rule, deterministic and with no list of job titles. A table's FIRST COLUMN keys
its rows (:func:`kb_verify_table.keyed_tables` — the one reading of "the first column
is the row's key"). A question names a row case only when ALL of this holds:

1. it SAYS the key whole, or one ``/``-separated alternative of it (abbreviations read
   through the shared dictionary, :func:`kb_query_norm.normalize_query`; a word typed
   with marks matches with its marks — "phép năm" never names the row "Nam");
2. the row's OWN table is about the question: the paragraph introducing the table,
   its header and that row cover the question's topic (:func:`covers_topic`) — the rest
   of the document does not count (a budget table inside a document that elsewhere
   mentions leave is not about leave);
3. when the question asks a quantity ("bao nhiêu", "mấy"), that row carries a figure,
   in the asked unit when the question states one
   (:func:`kb_calc_structure.asked_units`, the closed unit vocabulary) — "Tháng 1 |
   Thưởng Tết" answers no "bao nhiêu";
4. another document is a RIVAL — it is on the topic, never mentions the named key, and
   demonstrably speaks for ANOTHER case: it names another key of the same table, or
   the branch reader (:func:`kb_branch.branches`) counts at least two of its sections
   as competing cases against the row's section ("Nhân viên nữ …" / "Nhân viên nam
   …"). A document that merely does not mention the key — a universal rule in one
   section — is not a rival and stays.

Rival documents are dropped before compose (:func:`narrow_named`, called by
:func:`kb_clarify.decide`) and may not be cited (:func:`off_case_ids`, read by
:func:`kb_verify_subject.subject_offences`) — one definition, so the narrowing and
the verifier cannot disagree. Any condition in doubt ⇒ ``None``: the pool and the
verdict are exactly what they were. Rows a heading already carries (a workbook row
is its own section) are :mod:`kb_branch`'s, untouched.

Precedence: a named row case is decided HERE and the heading rule is then not asked
(both callers). A question that says the whole key "cán bộ nhân viên văn phòng" also
carries the words of the headings "Nhân viên nữ" / "Nhân viên nam"; read as heading
words they narrowed the pool to the other document and dropped the row (replay of
the CI pool, 2026-12-09).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Collection, Sequence

from . import kb_branch
from . import kb_verify_table as table
from .eval.grounding import claim_unit, numeric_claim_occurrences
from .kb_calc_structure import asked_units
from .kb_clarify_terms import covers_topic, shared_words, tokens, topic_terms, words
from .kb_query_norm import normalize_query

logger = logging.getLogger("agentos.runtime.ai.kb_branch_rows")

#: A table needs at least this many differently-keyed rows for a key to be a CASE.
MIN_ROWS = 2

#: Separators between the alternatives of ONE row key ("Phó phòng/ASM trở lên").
_ALTERNATIVES = re.compile(r"\s*[/;]\s*")


@dataclass(frozen=True)
class RowCase:
    """The row key(s) a question names and what that decides about the pool."""

    #: The named keys as the table writes them (for logs and tests).
    labels: tuple[str, ...]
    #: Documents holding a named row — the case's own evidence.
    documents: frozenset[int]
    #: Documents on the topic that speak for ANOTHER case and never mention the key.
    rival_documents: frozenset[int]


def _int(raw: Any) -> int | None:
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _forms(key: str) -> tuple[str, ...]:
    """What the question may say to name ``key``: each alternative as written and with
    the shared abbreviations expanded (the question itself arrives expanded)."""
    out: list[str] = []
    for part in (key, *_ALTERNATIVES.split(key)):
        for form in (part.strip(), normalize_query(part.strip())):
            if form and form not in out:
                out.append(form)
    return tuple(out)


def _named_form(question: str, key: str) -> str:
    """The longest form of ``key`` the question says WHOLE, ``""`` when it says none.
    Marks count where typed (:func:`shared_words`): "phép năm" never names "Nam"."""
    said = [form for form in _forms(key)
            if tokens(form) and tokens(form) <= shared_words(question, form)
            and table.said(question, form)]
    return max(said, key=lambda form: len(words(form)), default="")


def _mentions(text: str, forms: Sequence[str]) -> bool:
    return any(table.said(text, form) for form in forms)


def _answers(question: str, row: Sequence[str]) -> bool:
    """Condition 3: does ``row`` hold what a quantity question asks for? ``True`` when
    the question asks no quantity. Fails toward "no" on anything it cannot read."""
    asked = asked_units(question)
    if not asked:
        return True
    units: set[str | None] = set()
    for cell in row[1:]:
        if table.cell_claims(cell):
            units.update(claim_unit(cell, c) for c in numeric_claim_occurrences(cell))
    if not units:
        return False
    bases = {unit.split("/")[0] for unit in units if unit}
    return all(unit is None or unit.split("/")[0] in bases for unit in asked)


def _splits_by_case(doc_hits: Sequence[dict[str, Any]], own: dict[str, Any], *,
                    question: str, key_words: frozenset[str]) -> bool:
    """Condition 4, second half: does ONE document hold at least two sections the
    branch reader counts as competing cases of the question against the named row's
    section (:func:`kb_branch.branches`, the key's words set aside, the row's section
    as the reference)? Two cases in one document ("Nhân viên nữ …", "Nhân viên nam
    …") mean it is divided by case; a single section proves nothing."""
    def covers(text: str, terms: Collection[str]) -> bool:
        return covers_topic(text, frozenset(terms) - key_words)

    top = 1.0 + max((float(h.get("score") or 0.0) for h in doc_hits), default=0.0)
    found = kb_branch.branches([dict(own, score=top), *doc_hits], question=question,
                               score_ratio=None, covers=covers)
    if found is None:
        return False
    return len({c.terms for c in found.rivals}) >= 2


def named_case(hits: Sequence[dict[str, Any]], *, question: str) -> RowCase | None:
    """The row case ``question`` names in ``hits``, or ``None`` (the module docstring
    lists the four conditions; any of them in doubt ⇒ ``None``)."""
    if not (question or "").strip():
        return None
    found: list[tuple[str, str, table.KeyedTable, Sequence[str], dict[str, Any]]] = []
    for hit in hits or ():
        for keyed in table.keyed_tables(hit):
            if len({" ".join(words(k)) for k in keyed.keys}) < MIN_ROWS:
                continue
            for row in keyed.rows:
                form = _named_form(question, row[0])
                if form:
                    found.append((row[0], form, keyed, row, hit))
    if not found:
        return None
    # "nhân viên thử việc" says both the row "Nhân viên" and "Nhân viên thử việc":
    # the key said by the MOST words is the case (kb_branch.named_branch's rule).
    most = max(len(words(form)) for _k, form, *_rest in found)
    found = [f for f in found if len(words(f[1])) == most]
    key_words = frozenset(w for _k, form, *_rest in found for w in words(form))
    topic = topic_terms(question) - key_words
    found = [f for f in found  # conditions 2 and 3, per named row
             if covers_topic(" ".join((f[2].intro, *f[2].header, *f[3])), topic)
             and _answers(question, f[3])]
    own = {_int(hit.get("document_id")) for *_rest, hit in found}
    if not found or None in own:
        return None
    labels = tuple(dict.fromkeys(key for key, *_rest in found))
    forms = tuple(form for key in labels for form in _forms(key))
    others = tuple(form for _k, _f, keyed, _r, _d in found for key in keyed.keys
                   if key not in labels for form in _forms(key))
    by_doc: dict[int, list[dict[str, Any]]] = {}
    for hit in hits or ():
        doc = _int(hit.get("document_id"))
        if doc is not None and doc not in own:
            by_doc.setdefault(doc, []).append(hit)
    rivals: set[int] = set()
    for doc, doc_hits in by_doc.items():
        text = "\n".join(" ".join(str(h.get(f) or "") for f in ("title", "section_path", "text"))
                         for h in doc_hits)
        if _mentions(text, forms) or not covers_topic(text, topic):
            continue  # speaks about the named case, or about something else: neutral
        if _mentions(text, others) or any(
                _splits_by_case(doc_hits, hit, question=question, key_words=key_words)
                for *_rest, hit in found):
            rivals.add(doc)
    if not rivals:
        return None
    return RowCase(labels, frozenset(d for d in own if d is not None), frozenset(rivals))


def narrow(hits: Sequence[dict[str, Any]], case: RowCase) -> list[dict[str, Any]]:
    """``hits`` without the rival documents' passages, order kept. Never widens."""
    return [h for h in hits or () if _int(h.get("document_id")) not in case.rival_documents]


def narrow_named(hits: Sequence[dict[str, Any]], *,
                 question: str) -> list[dict[str, Any]] | None:
    """R-1 for a row case: the evidence without the rival documents, or ``None`` when
    the question names no row case (the pool is then used as is)."""
    case = named_case(hits, question=question)
    if case is None:
        return None
    logger.info("kb row case: question names %d table row key(s) of document(s) %s; "
                "rival document(s) %s dropped", len(case.labels),
                sorted(case.documents), sorted(case.rival_documents))
    return narrow(hits, case)


def off_case_ids(hits: Sequence[dict[str, Any]], *, question: str) -> frozenset[int]:
    """Chunk ids an answer may NOT cite: the passages :func:`narrow` drops."""
    case = named_case(hits, question=question)
    if case is None:
        return frozenset()
    kept = {id(h) for h in narrow(hits, case)}
    return frozenset(int(h["chunk_id"]) for h in hits or ()
                     if id(h) not in kept and h.get("chunk_id") is not None)


__all__ = ["MIN_ROWS", "RowCase", "named_case", "narrow", "narrow_named", "off_case_ids"]
