"""Compact citation fields — R-4 of spec ``kb-feedback-wave`` (#1 of the HR feedback).

HR's complaint: "căn cứ dài dòng; phải tải văn bản mới xem được". A citation used
to ship the whole retrieved chunk (320 chars of whatever the passage happened to
start with) plus the raw structural ladder, so the employee read a wall of text
that often did not contain the sentence their answer came from.

Three deterministic, model-free functions fix that; each is a pure string rule so
it is unit-testable without a DB and cannot drift per surface:

:func:`section_label`  the readable leaf of a ``section_path`` ("Bảng phụ cấp ·
                       Trực cuối tuần", "Điều 5. Nghỉ phép hằng năm") instead of
                       the full ladder, which the FE still has in ``section_path``.
:func:`snippet_for`    ≤ :data:`SNIPPET_CHARS` characters AROUND THE SENTENCE that
                       matches the question, cut on word boundaries — never
                       mid-word and never mid-figure.
:func:`doc_code_from_text`
                       the document code PRINTED IN the content ("Mã hiệu:
                       01-QD/TC/HDCV/FRT"), for the documents whose ``doc_code``
                       column was never filled in by the uploader.

Nothing here invents text: the snippet is a verbatim window of the stored passage
(with "…" marking the cut), and the fallback code is a substring of the document
itself. The verifier is untouched — it still runs on what the model wrote, not on
these display fields.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

from .kb_answer_prompt import SNIPPET_CHARS
from .kb_clarify_terms import topic_terms, words

#: Cap for :func:`section_label`. A section heading is a label on a chip in the
#: citation list, not a paragraph.
SECTION_LABEL_CHARS = 140

#: Marks a snippet that was cut. Counted INSIDE :data:`SNIPPET_CHARS`, so the
#: field never exceeds the budget the FE lays out for.
ELLIPSIS = "…"

#: Markdown heading markers at the start of a line — stripped from a snippet so an
#: excerpt reads as prose. The heading text itself is KEPT (it is the row's label
#: for a spreadsheet block, and often the only name the passage carries).
_LEADING_HASHES_RE = re.compile(r"^\s*#{1,6}\s*", re.M)

#: "Mã hiệu: 01-QD/TC/HDCV/FRT", "Mã tài liệu: HD-01/FRT", "Số: 40/QĐ-FRT".
#:
#: The LABEL is case-insensitive (``(?i:…)``) but the CODE is not: a document code
#: carries at least one upper-case letter, which is what separates it from the
#: prose that follows an ordinary "số" ("số lượng nhân viên") and from a date
#: ("Số: 30/09/2026" — digits and slashes only). The lookahead enforces exactly
#: that, so the rule stays a RECOGNISER rather than a guess.
DOC_CODE_RE = re.compile(
    r"(?i:mã\s*hiệu|mã\s*tài\s*liệu|số\s*hiệu|số)\s*[:.\-–]?\s*"
    r"(?P<code>(?=\S*[A-ZĐ])[0-9A-ZĐ][0-9A-ZĐƯƠÂÊÔÁÀẢÃẠ./\-]{2,39})"
)

#: Longest code accepted, after trailing punctuation is trimmed.
DOC_CODE_CHARS = 40


def section_label(section_path: str) -> str:
    """The readable leaf of ``section_path`` — what a citation chip should show.

    ``"Bảng phụ cấp › Bảng phụ cấp · Trực cuối tuần"`` → ``"Bảng phụ cấp · Trực
    cuối tuần"``; ``"Chương II › Điều 5"`` → ``"Điều 5"``. The ladder is not lost:
    ``section_path`` still travels on the citation, so the FE can show the full
    path on demand. Empty in, empty out (a flat document's preamble has no label
    and must not get a fabricated one).

    R-5 (``kb-quality-wave-2``): the label is also stripped of SPREADSHEET CELL
    COORDINATES here, at the one place it is produced, so "dòng 154" cannot reach
    the Căn cứ chip, the FAQ source column or the stored transcript row — and the
    label is safe to reuse as the replacement text when the same coordinate is
    scrubbed out of the answer (:mod:`kb_cell_coords`). Doing it here rather than
    per surface is what makes the guarantee independent of whether the
    ``sheet_relabel`` backfill has run on the corpus.

    When the leaf is ONLY an address (``"Bảng phí › dòng 12"`` → ``"dòng 12"``),
    the nearest coordinate-free ANCESTOR is used instead (``"Bảng phí"``). That
    is still a verbatim segment of this document's own path — not a guess — and
    it beats handing the FE an empty chip for every legacy workbook row.
    """
    from services.runtime.knowledge.structure import PATH_SEPARATOR

    from .kb_cell_coords import without_coords

    parts = [p.strip() for p in str(section_path or "").split(PATH_SEPARATOR)]
    for part in reversed([p for p in parts if p]):
        label = without_coords(part[:SECTION_LABEL_CHARS]).strip()
        if label:
            return label
    return ""


def with_section_label(row: Mapping[str, Any]) -> dict[str, Any]:
    """``row`` plus ``section_label`` for its own ``section_path``.

    The ROW adapter of :func:`section_label`, kept here beside the rule so every
    admin read path (FAQ list, FAQ detail, the approval queue) shows the SAME
    coordinate-free leaf the chat citation chip shows, with no surface re-deriving
    it. R-5 was closed on the chat path first and the FAQ admin reads kept shipping
    the raw ladder (TD-0407), which is exactly what a second copy of a label rule
    buys: two answers to "what is this section called".

    Additive — the raw ladder STAYS on ``section_path``, so a screen that wants the
    full path still has it, and an empty/absent path yields ``""`` rather than a
    fabricated name.
    """
    return {**row, "section_label": section_label(str(row.get("section_path") or ""))}


def doc_code_from_text(text: str) -> str:
    """The document code printed INSIDE ``text``, or ``""``.

    For the documents whose ``kb_document.doc_code`` is NULL because whoever
    uploaded the file left the field blank — the code is usually in the first
    lines of the document itself ("Mã hiệu: 01-QD/TC/HDCV/FRT"). First match wins:
    a document states its own code before it quotes anyone else's.
    """
    match = DOC_CODE_RE.search(str(text or ""))
    if match is None:
        return ""
    return match.group("code").strip(" .,;:-–/")[:DOC_CODE_CHARS]


def _plain(text: str) -> str:
    """One-line, heading-marker-free, coordinate-free form of a passage.

    Display only, and the ONE place the excerpt's body is produced — so both the
    short-passage path and the windowed path of :func:`snippet_for` are covered by
    the same R-5 rule and a window can never be cut around an address that is
    about to be removed.
    """
    from .kb_cell_coords import without_coords

    return " ".join(
        without_coords(_LEADING_HASHES_RE.sub("", str(text or ""))).split())


def _best_sentence(sentences: list[str], terms: frozenset[str]) -> int:
    """Index of the sentence sharing the most words with ``terms`` (ties → first).

    ``terms`` are the question's TOPIC words (question words already dropped by
    :func:`kb_clarify_terms.topic_terms`), so a shared "được"/"bao nhiêu" cannot
    out-vote a shared "phụ cấp". Both sides go through the ONE splitter
    (:func:`kb_clarify_terms.words`), so punctuation stuck to a word ("Mức:")
    never decides the match. No terms ⇒ 0, i.e. the passage's own opening, which is
    also the tie-break: when nothing distinguishes two sentences the beginning of
    the passage carries its subject.
    """
    if not terms:
        return 0
    best, best_score = 0, 0
    for i, sentence in enumerate(sentences):
        score = len(terms & set(words(sentence)))
        if score > best_score:
            best, best_score = i, score
    return best


def _window(body: str, around: int, limit: int) -> str:
    """``limit``-char window of ``body`` containing offset ``around``, word-cut."""
    half = max(0, (limit - 1) // 2)
    start = max(0, min(around - half, len(body) - limit))
    end = min(len(body), start + limit)
    if start > 0:
        cut = body.find(" ", start)
        start = len(body) if cut == -1 else cut + 1
    if end < len(body):
        cut = body.rfind(" ", start, end)
        if cut > start:
            end = cut
    piece = body[start:end].strip()
    if start > 0:
        piece = ELLIPSIS + piece
    if end < len(body):
        piece = piece + ELLIPSIS
    return piece.strip()


def snippet_for(text: str, query: str = "", *, limit: int = SNIPPET_CHARS) -> str:
    """At most ``limit`` characters of ``text``, centred on the matching sentence.

    Verbatim (only whitespace is collapsed, leading ``#`` markers removed and —
    R-5 — spreadsheet cell coordinates dropped) and cut on WORD boundaries in both
    directions, so a grouped figure ("1.500.000") or a date can never be shown
    halved — a half number read as a policy amount is exactly the kind of
    silent-wrong this project refuses. ``…`` marks each cut end and is counted
    inside the budget.

    The coordinate is DROPPED rather than renamed: this field is a verbatim window
    of the stored passage, and inserting a row name the passage does not contain
    would break that contract. The excerpt keeps the heading's sheet name (the
    only name the row actually carries) and loses just the address an employee
    could not use.
    """
    body = _plain(text)
    cap = max(16, int(limit))
    if len(body) <= cap:
        return body
    from .kb_answer_verify import split_sentences

    sentences = split_sentences(body) or [body]
    pick = _best_sentence(sentences, topic_terms(query) if query else frozenset())
    sentence = sentences[pick]
    at = body.find(sentence)
    if at < 0:
        at = 0
    # Centre on the sentence's MIDDLE when it fits, on its start when it does not
    # (a long sentence's opening carries the subject).
    anchor = at + min(len(sentence), cap) // 2
    return _window(body, anchor, cap - len(ELLIPSIS))


def compact_fields(
    *, text: str, section_path: str, doc_code: Any, query: str = "",
    limit: int = SNIPPET_CHARS,
) -> dict[str, Any]:
    """The three R-4 fields for one citation, from the passage it was built from.

    Returned as a dict so the citation builder stays a single literal and both
    builders (chunk hit and FAQ) fill the same keys from the same rule.
    """
    code = str(doc_code or "").strip() or doc_code_from_text(text)
    return {
        "doc_code": code or None,
        "section_label": section_label(section_path),
        "snippet": snippet_for(text, query, limit=limit),
    }


__all__ = [
    "DOC_CODE_CHARS", "DOC_CODE_RE", "ELLIPSIS", "SECTION_LABEL_CHARS",
    "compact_fields", "doc_code_from_text", "section_label", "snippet_for",
    "with_section_label",
]
