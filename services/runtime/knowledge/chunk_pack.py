"""How document sections are packed into chunks (spec ``kb-harness-hardening`` R-8).

Split out of :mod:`services.runtime.knowledge.structure` to keep both files inside
their code-health size budget. The splitter still owns the section ladder and
:func:`~services.runtime.knowledge.structure.chunk_section_text`; this module owns the
level above it — which sections travel together into ONE chunk, and what text the
vector is built from.

Why: the splitter cuts at every marker, so an ``Điều`` with two ``Khoản`` became three
chunks, one of them nothing but the 26-char heading ``Điều 5. Nghỉ phép hằng năm``. A
heading alone is retrieval noise, and a clause pulled out of its article loses the
conditions stated one level up. Sections are left exactly as they were — they are the
citable address and the FAQ binding key ``(document_id, ord)`` — and only the PACKING
changes, so nothing here can move a stored pointer.

Pure functions, no I/O, no LLM: the same Markdown always yields the same chunks.
"""
from __future__ import annotations

import re

# The repo's one plain-text token estimator (~4 chars/token). Imported, not re-derived:
# two heuristics would let the same Điều be "short" in one place and "long" in another.
from services.runtime.cost_optimization.context_compressor import _estimate_tokens

from .structure import (
    CHUNK_BUDGET_CHARS,
    CHUNK_OVERLAP_CHARS,
    PATH_SEPARATOR,
    RANK_DIEU,
    Section,
    _vn_marker,
    chunk_section_text,
    is_nested_path,
    lead_in_line,
)

#: Token ceiling for keeping a whole Điều (article) in ONE chunk (R-8), measured with
#: :func:`_estimate_tokens`. 300 == ``CHUNK_BUDGET_CHARS / 4`` on purpose: a kept-whole
#: Điều must fit the char budget too, or :func:`chunk_section_text` would split it
#: straight back and the rule would quietly not apply (:func:`_fits_one_chunk` checks
#: both, so integer-division rounding cannot slip through either). It also leaves the
#: retrieval model's 512-token window room for the breadcrumb prefix and the provider's
#: ``passage:`` instruction.
ARTICLE_BUDGET_TOKENS = 300


def _is_dieu(section: Section) -> bool:
    """True when the section's own (deepest) level is an ``Điều``.

    The label is re-read with the parser that produced it, so ``"Điều 5"`` is rank
    :data:`~services.runtime.knowledge.structure.RANK_DIEU` while a heading that merely
    starts with the word (``"Điều lệ công ty"``) stays a heading. No second pattern.
    """
    levels = [p for p in (section.section_path or "").split(PATH_SEPARATOR) if p]
    marker = _vn_marker(levels[-1], in_dieu=False) if levels else None
    return marker is not None and marker[0] == RANK_DIEU


def _is_descendant(child: Section, parent: Section) -> bool:
    """True when ``child`` sits strictly inside ``parent``'s section path."""
    return is_nested_path(child.section_path, parent.section_path)


def _is_bare_heading(section: Section) -> bool:
    """True when the section body is a single line — nothing but its own heading.

    ``split_sections`` cuts at every marker, so a section's marker line is always its
    FIRST line: a single non-blank line means the level opened and its content went to
    child sections (``Điều 5. Nghỉ phép hằng năm`` with its Khoản) — the 26-char chunk
    R-8 removes. A clause carries its text ON the marker line (``1. Nhân viên được nghỉ
    12 ngày``) and is one line too, which is why this is only ever asked about a section
    that something else descends from. Syntax only, no judgement about meaning.
    """
    return len([line for line in section.text.split("\n") if line.strip()]) == 1


def _fits_one_chunk(text: str, *, budget: int) -> bool:
    """Whether ``text`` may stay ONE chunk: inside BOTH the token and char budget."""
    return len(text) <= budget and _estimate_tokens(text) <= ARTICLE_BUDGET_TOKENS


def _spans(sections: list[Section]) -> list[tuple[Section, ...]]:
    """Group sections into packing spans: an ``Điều`` with its Khoản, or one section.

    Contiguous by construction (a child always follows its parent in document order).
    """
    out: list[tuple[Section, ...]] = []
    index = 0
    while index < len(sections):
        head = sections[index]
        end = index + 1
        if _is_dieu(head):
            while end < len(sections) and _is_descendant(sections[end], head):
                end += 1
        out.append(tuple(sections[index:end]))
        index = end
    return out


def _span_bodies(
    span: tuple[Section, ...], lead: str, *, budget: int, overlap: int,
) -> list[tuple[str, Section]]:
    """``(chunk body, section to cite)`` for one span; ``lead`` is text prepended."""
    texts = [section.text for section in span]
    if lead:
        texts[0] = f"{lead}\n{texts[0]}"
    if len(span) > 1 and _fits_one_chunk("\n".join(texts), budget=budget):
        # R-8: a short Điều is ONE chunk, cited as the Điều — not as its first Khoản.
        return [("\n".join(texts), span[0])]
    out: list[tuple[str, Section]] = []
    carry = ""
    lead_in = ""
    for section, text in zip(span, texts):
        body = f"{carry}\n{text}" if carry else text
        if len(span) > 1 and section is span[0] and (
                _is_bare_heading(section) or lead_in_line(section.text)):
            # Over budget: split by Khoản as before, but the Điều heading leads the
            # first Khoản instead of becoming a chunk of its own. R-8: so does a
            # head that ENDS with a lead-in ("… cần tuân thủ:"), and that lead-in
            # then opens every further Khoản chunk too — the clauses are its list
            # and rarely repeat its topic.
            carry = body
            lead_in = lead_in_line(section.text)
            continue
        if not carry and lead_in:
            body = f"{lead_in}\n{text}"
        carry = ""
        out.extend((piece, section) for piece
                   in chunk_section_text(body, budget=budget, overlap=overlap))
    if carry:
        out.append((carry, span[0]))
    return out


def pack_bodies(
    sections: list[Section], *, budget: int = CHUNK_BUDGET_CHARS,
    overlap: int = CHUNK_OVERLAP_CHARS,
) -> list[tuple[str, Section]]:
    """``(chunk body, section to cite)`` for a whole document (R-8).

    Two rules, both purely structural:

    * an ``Điều`` and its ``Khoản`` are ONE chunk while they fit
      :data:`ARTICLE_BUDGET_TOKENS` and the char budget, cited as the Điều; over budget
      they fall back to a chunk per Khoản exactly as before. A document with no ``Điều``
      is still split by heading, unchanged.
    * a section that is nothing but the heading of what follows it never becomes a
      chunk: its text leads the first chunk underneath it. With nothing underneath (a
      heading followed by a sibling, or the document's last line) it is left out: its
      ``kb_section`` row still records the level and its path, and a chunk whose whole
      body is a heading is retrieval noise — the defect R-8 removes. Exception: a
      document of NOTHING but headings keeps them, because emitting zero chunks would
      make a parsed upload look like an empty one.
    """
    spans = _spans(sections)
    out: list[tuple[str, Section]] = []
    lead = ""
    lead_of: Section | None = None
    for position, span in enumerate(spans):
        head = span[0]
        if lead_of is not None and not _is_descendant(head, lead_of):
            lead, lead_of = "", None  # nothing underneath it — see the docstring
        following = spans[position + 1][0] if position + 1 < len(spans) else None
        if (len(span) == 1 and _is_bare_heading(head)
                and following is not None and _is_descendant(following, head)):
            lead = f"{lead}\n{head.text}" if lead else head.text
            lead_of = head
            continue
        out.extend(_span_bodies(span, lead, budget=budget, overlap=overlap))
        lead, lead_of = "", None
    if lead and not out:
        out.append((lead, sections[0]))
    return out


#: An HTML line break inside a Markdown table cell (``<br>``, ``<br/>``, ``<br />``) —
#: how the PDF/Office renderers keep a cell's line wrap inside one ``|…|`` row.
_CELL_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)


def index_body(text: str) -> str:
    """The chunk body AS INDEXED (#2967 B10): cell line breaks become spaces.

    A hotel-limit cell rendered ``Khách<br>sạn<br>tối đa`` embeds as markup glued to
    the words around it; the stored/cited text keeps the ``<br>`` (the display needs
    the line breaks), only the vector input is normalised. The lexical leg already
    drops the tag (``to_tsvector('simple', …)`` parses ``<br>`` as a tag token), so
    this aligns the vector leg with it.
    """
    return _CELL_BREAK.sub(" ", text or "")


def chunk_embedding_text(section_path: str, text: str, title: str = "") -> str:
    """The text a chunk is EMBEDDED as: ``title › breadcrumb``, newline, body (R-8).

    Stored and cited text stays the body — the breadcrumb only enters the vector, so
    "Điều 5 › Khoản 2" is part of what a question is matched against without being
    quoted back at the user. The lexical leg already works this way (``kb_chunk.tsv`` is
    generated over ``doc_title || section_path || text``), so this aligns the two legs
    rather than inventing a rule for one of them. Must stay the ONE composer: ingest and
    the re-embed CLI both call it, and a vector built from different text than the live
    write path depresses every score with nothing failing loudly.

    #2967 B10: the DOCUMENT TITLE leads the head. A one-chunk table document
    ("Chính sách khám sức khoẻ cho cấp quản lý 2026") names its subject ("quản lý")
    only in the title, so a chunk indexed without it cannot be found by that subject.
    """
    path, title = (section_path or "").strip(), (title or "").strip()
    if title and path.startswith(title):
        title = ""  # a Markdown H1 already put the title at the head of the breadcrumb
    head = PATH_SEPARATOR.join(p for p in (title, path) if p)
    body = index_body(text)
    return f"{head}\n{body}" if head else body


__all__ = ["ARTICLE_BUDGET_TOKENS", "chunk_embedding_text", "index_body", "pack_bodies"]
