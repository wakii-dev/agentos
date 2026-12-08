"""Deterministic structural splitting of KB documents (spec T-3, R-04; ADR-0047 §4).

Pure functions, no LLM, no I/O — the same Markdown always yields the same
sections/chunks (so ``content_hash`` is a stable incremental-sync key, R-19).

Why structure instead of the legacy fixed 512-char cut: a citation must be able
to say "Điều 5 · Khoản 2". That is only possible if the chunk knows which
Chương/Mục/Điều/Khoản it came from, so the splitter walks Vietnamese legal
structure *and* Markdown headings and records a ``section_path``.

Recognised level markers (rank = depth in the path; lower binds outer):

====  ==========================  ==========================================
rank  marker                      example line
====  ==========================  ==========================================
1..6  Markdown ATX heading        ``## Quy định nghỉ phép``
9     ``Phụ lục <số|số La Mã>``   ``PHỤ LỤC 02: PHỤ CẤP CÔNG TÁC``
10    ``Chương <số|số La Mã>``    ``Chương II — Chế độ nghỉ``
11    ``Mục <số>``                ``Mục 1. Nghỉ hằng năm``
12    ``Điều <số>``               ``Điều 5. Nghỉ phép hằng năm``
13    ``Khoản <số>`` / ``N.``     ``2. Nhân viên được nghỉ 12 ngày``
====  ==========================  ==========================================

``Phụ lục`` ranks ABOVE ``Chương`` on purpose: an annex is a peer of the body of the
decision, not a subdivision of its last clause. Before it existed, all four annex
tables of doc 227 — the rate grids this wave is about — carried
``section_path="Điều 5 › Khoản 4"``, so a citation could not say "Phụ lục 02" and
retrieval had no signal that a table had started (R-1).

A Markdown heading whose text *is* a Vietnamese marker takes the Vietnamese rank
(so ``## Chương II`` nests an ``### Điều 5`` correctly). A bare ``N.`` line is
only a Khoản when an ``Điều`` is already open — otherwise an ordinary numbered
list in a non-legal document would explode into one section per bullet.

Markers are never recognised inside a Markdown table block or a fenced code
block, and chunking never splits such a block (a half table is unusable as
evidence — an over-budget table is emitted whole on purpose).

Sections are the citable addresses and the FAQ binding key (``(document_id, ord)``),
so they are split at EVERY marker; chunks are the embeddable units and are packed one
level coarser by :mod:`chunk_pack` (spec ``kb-harness-hardening`` R-8): an ``Điều``
that fits its token budget stays ONE chunk instead of one per ``Khoản``, and a section
that is nothing but a heading never becomes a chunk. The vector is built there from
``breadcrumb + body``; the stored and cited text is the body.

Page numbers: the canonical Part A materializer emits page *counts*, not page
offsets, so ``page_from`` is populated only when the Markdown carries explicit
``<!-- page: N -->`` markers (the convention a future paginating parser or an
upstream converter can emit). Markers are stripped from the stored text.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

# Char budget per chunk + overlap. Module constants (not env config): they are a
# property of the retrieval design, identical in every deployment, and changing
# them invalidates stored embeddings — so they belong next to the splitter.
CHUNK_BUDGET_CHARS = 1200
CHUNK_OVERLAP_CHARS = 150
PATH_SEPARATOR = " › "


def is_nested_path(child_path: str | None, parent_path: str | None) -> bool:
    """True when ``child_path`` sits strictly inside ``parent_path`` (``Điều 4 › Khoản 1``
    inside ``Điều 4``). The pathless preamble heads nothing. The ONE nesting rule:
    chunk packing (``chunk_pack``) and the FAQ source run (``section_tree``) both ask it."""
    parent = str(parent_path or "")
    return bool(parent) and str(child_path or "").startswith(parent + PATH_SEPARATOR)

# Ranks: Markdown heading depth 1..6, then the Vietnamese legal ladder.
# ``Phụ lục`` is OUTSIDE the Chương ladder, not below it: an annex is a peer of the
# body of the decision (doc 227 carries four of them AFTER ``Điều 5 › Khoản 4``), so a
# rank of 9 drops every open Chương/Mục/Điều/Khoản when one opens — which is the whole
# point, since all four annex tables were citing ``Điều 5 › Khoản 4`` before (R-1).
RANK_PHU_LUC = 9
RANK_CHUONG = 10
RANK_MUC = 11
RANK_DIEU = 12
RANK_KHOAN = 13

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_PAGE_MARKER_RE = re.compile(r"^\s*<!--\s*page\s*:\s*(\d+)\s*-->\s*$", re.IGNORECASE)
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_NUMBER = r"(\d{1,3}|[IVXLCDM]{1,7})"
_CHUONG_RE = re.compile(rf"^chương\s+{_NUMBER}\b", re.IGNORECASE)
_MUC_RE = re.compile(rf"^mục\s+{_NUMBER}\b", re.IGNORECASE)
_DIEU_RE = re.compile(rf"^điều\s+{_NUMBER}\b", re.IGNORECASE)
_KHOAN_RE = re.compile(rf"^khoản\s+{_NUMBER}\b", re.IGNORECASE)
# ``Phụ lục 02: …`` / ``PHỤ LỤC II`` / a bare ``Phụ lục 1`` line. The trailing group is
# a HEADING-SHAPE guard the other four markers do not need: a document refers to its
# own annexes in running text, and doc 227 does it in the middle of a sentence —
# "Phụ lục 03 (01.03-QD/TC/HDCV/FRT) ban hành kèm theo quy định này." Without the
# guard that line opens a bogus ``Phụ lục 03`` section inside ``Điều 5``, silently
# re-addressing every chunk under it. So the marker must END the line or be followed
# by a title separator (``:`` ``.`` ``-``), which is how all four real annex headings
# of the measured corpus are written.
_PHU_LUC_RE = re.compile(
    rf"^phụ\s*lục\s+{_NUMBER}\s*(?:$|[:：.\-–—]\s*\S)", re.IGNORECASE)
# Bare clause line: "2. text" / "2) text" — Khoản only inside an open Điều.
_BARE_KHOAN_RE = re.compile(r"^(\d{1,3})\s*[.)]\s+\S")
_WS_RUN_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class Section:
    """One structural unit of a document (the ``kb_section`` row shape)."""

    ord: int
    section_path: str
    text: str
    content_hash: str
    page_from: int | None


@dataclass(frozen=True)
class Chunk:
    """One embeddable slice of a :class:`Section` (the ``kb_chunk`` row shape)."""

    ord: int
    section_ord: int
    section_path: str
    text: str
    page_from: int | None


def find_page_markers(text: str) -> tuple[int, ...]:
    """Page numbers declared by ``<!-- page: N -->`` markers, in order."""
    return tuple(
        int(m.group(1))
        for m in (_PAGE_MARKER_RE.match(line) for line in (text or "").splitlines())
        if m
    )


def normalize_section_text(text: str) -> str:
    """Whitespace-normalised form used for hashing (stable across re-exports)."""
    return _WS_RUN_RE.sub(" ", (text or "").replace("\u00a0", " ")).strip()


def content_hash(text: str) -> str:
    """sha256 of the normalised section text (incremental-sync key, R-19)."""
    return hashlib.sha256(normalize_section_text(text).encode("utf-8")).hexdigest()


def _vn_marker(line: str, *, in_dieu: bool) -> tuple[int, str] | None:
    """Rank + canonical label when ``line`` opens a Vietnamese legal level."""
    s = line.strip()
    for regex, rank, word in (
        (_PHU_LUC_RE, RANK_PHU_LUC, "Phụ lục"),
        (_CHUONG_RE, RANK_CHUONG, "Chương"),
        (_MUC_RE, RANK_MUC, "Mục"),
        (_DIEU_RE, RANK_DIEU, "Điều"),
        (_KHOAN_RE, RANK_KHOAN, "Khoản"),
    ):
        m = regex.match(s)
        if m:
            num = m.group(1)
            # Roman numerals are canonicalised to upper case; digits are unchanged.
            return rank, f"{word} {num.upper() if num.isalpha() else num}"
    if in_dieu:
        m = _BARE_KHOAN_RE.match(s)
        if m:
            return RANK_KHOAN, f"Khoản {m.group(1)}"
    return None


def _marker_for(line: str, *, in_dieu: bool) -> tuple[int, str] | None:
    """Rank + label when ``line`` opens a new level (heading or VN marker)."""
    heading = _HEADING_RE.match(line)
    if heading:
        title = heading.group(2).strip()
        return _vn_marker(title, in_dieu=in_dieu) or (len(heading.group(1)), title)
    return _vn_marker(line, in_dieu=in_dieu)


def _is_table_line(line: str) -> bool:
    return line.lstrip().startswith("|")


def _path_str(path: list[tuple[int, str]]) -> str:
    return PATH_SEPARATOR.join(label for _, label in path)


def _apply_marker(path: list[tuple[int, str]], rank: int, label: str) -> list[tuple[int, str]]:
    """Drop every level at or below ``rank``, then open ``label`` at ``rank``."""
    kept = [entry for entry in path if entry[0] < rank]
    kept.append((rank, label))
    return kept


def split_sections(text: str) -> list[Section]:
    """Split canonical Markdown / plain text into structural sections.

    Text before the first marker becomes a section with an empty
    ``section_path`` (a flat document yields exactly one such section).
    """
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    sections: list[Section] = []
    path: list[tuple[int, str]] = []
    buf: list[str] = []
    cur_path = ""
    cur_page: int | None = None
    page: int | None = None
    in_fence = False
    buf_has_content = False

    def flush() -> None:
        nonlocal buf, buf_has_content
        body = "\n".join(buf).strip()
        if body:
            sections.append(Section(
                ord=len(sections), section_path=cur_path, text=body,
                content_hash=content_hash(body), page_from=cur_page,
            ))
        buf = []
        buf_has_content = False

    def keep(line: str) -> None:
        """Buffer a line; an empty section still tracks the latest page marker."""
        nonlocal buf_has_content, cur_page
        if not buf_has_content and line.strip():
            cur_page = page
            buf_has_content = True
        buf.append(line)

    for raw in lines:
        marker_page = _PAGE_MARKER_RE.match(raw)
        if marker_page and not in_fence:
            page = int(marker_page.group(1))
            continue
        if _FENCE_RE.match(raw):
            in_fence = not in_fence
            keep(raw)
            continue
        if in_fence or _is_table_line(raw) or not raw.strip():
            keep(raw)
            continue
        in_dieu = any(rank == RANK_DIEU for rank, _ in path)
        marker = _marker_for(raw, in_dieu=in_dieu)
        if marker is None:
            keep(raw)
            continue
        flush()
        path = _apply_marker(path, marker[0], marker[1])
        cur_path = _path_str(path)
        keep(raw)
    flush()
    return sections


# ── Chunking ─────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class _Unit:
    """An atomic packing unit; ``atomic`` blocks are never split or overlapped."""

    text: str
    atomic: bool


def _units(text: str) -> list[_Unit]:
    """Split section text into packing units (table/code blocks stay whole).

    Consecutive plain lines form ONE paragraph unit, so packing breaks *between*
    paragraphs rather than mid-paragraph (R-8: a long Điều with no Khoản is split by
    paragraph). A paragraph that alone exceeds the budget is still hard-split on word
    boundaries — ``atomic`` stays reserved for blocks that must never be cut.
    """
    units: list[_Unit] = []
    block: list[str] = []
    mode = ""  # "" | "table" | "fence" | "para"

    def close() -> None:
        nonlocal block, mode
        if block:
            units.append(_Unit("\n".join(block), atomic=mode in ("table", "fence")))
        block = []
        mode = ""

    for line in text.split("\n"):
        if mode == "fence":
            block.append(line)
            if _FENCE_RE.match(line):
                close()
            continue
        if _FENCE_RE.match(line):
            close()
            mode = "fence"
            block.append(line)
            continue
        if _is_table_line(line):
            if mode != "table":
                close()
            mode = "table"
            block.append(line)
            continue
        if mode == "table":
            close()
        if not line.strip():
            close()
            units.append(_Unit(line, atomic=False))
            continue
        mode = "para"
        block.append(line)
    close()
    return units


#: A line that introduces what follows it ("… cần tuân thủ:") — R-8, RCA group B.
_LEAD_IN_END = (":", "：")
#: A list item line: ``-``/``*``/``•``/``+`` bullets, ``1.``/``1)``, ``a)``/``đ.``.
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*•+]|\d{1,3}[.)]|[a-zđ][.)])\s+\S", re.IGNORECASE)


def lead_in_line(text: str) -> str:
    """The LAST non-blank line of ``text`` when it ends with ``:``, else ``""``.

    A lead-in ("Khi sử dụng mạng xã hội, cán bộ quản lý cần tuân thủ:") carries the
    topic of the list or table under it while the items rarely repeat it, so the two
    are only useful TOGETHER: an item without it is evidence about nothing, and the
    lead-in alone is a promise with no content (spec ``kb-learning-loop`` R-8). Pure
    syntax — the same rule for every document.
    """
    lines = [line.strip() for line in (text or "").split("\n") if line.strip()]
    return lines[-1] if lines and lines[-1].endswith(_LEAD_IN_END) else ""


def _continues_lead_in(unit: _Unit) -> bool:
    """Does ``unit`` belong to the list/table an open lead-in introduced?"""
    first = next((line for line in unit.text.split("\n") if line.strip()), "")
    return unit.atomic or bool(_LIST_ITEM_RE.match(first))


def _overlap_tail(text: str, budget: int) -> str:
    """Last ``budget`` chars of ``text``, trimmed to a word boundary."""
    if budget <= 0 or len(text) <= budget:
        return text.strip()
    tail = text[-budget:]
    cut = tail.find(" ")
    return (tail[cut + 1:] if cut != -1 else tail).strip()


def _hard_split(line: str, budget: int) -> list[str]:
    """Split one over-budget plain line on word boundaries (last-resort)."""
    words = line.split(" ")
    out: list[str] = []
    cur = ""
    for word in words:
        candidate = f"{cur} {word}".strip()
        if cur and len(candidate) > budget:
            out.append(cur)
            cur = word
        else:
            cur = candidate
    if cur:
        out.append(cur)
    return out or [line]


def chunk_section_text(
    text: str, *, budget: int = CHUNK_BUDGET_CHARS, overlap: int = CHUNK_OVERLAP_CHARS,
) -> list[str]:
    """Pack section text into ≤ ``budget`` char chunks with ``overlap`` carry-over.

    Invariant: every emitted chunk is ``<= budget`` chars **except** a table /
    fenced-code block, which is emitted whole even when over budget (half a table
    is useless as citable evidence). Overlap is skipped when the previous or the
    incoming unit is such a block, so rows are never duplicated.

    R-8 lead-in rule (:func:`lead_in_line`): a paragraph ending with ``:`` never ENDS
    a chunk — it moves to the chunk of the list/table it introduces — and while that
    list/table continues, every further chunk of it opens with the lead-in instead of
    the overlap tail. Both only where the result still fits the budget (or the
    incoming unit is an atomic block, which may exceed it anyway).
    """
    pieces: list[str] = []
    cur: list[str] = []
    cur_len = 0
    prev_atomic = False
    last_atomic = False
    lead = ""  # the open lead-in, while its list/table continues
    # Reserve room for the carry-over so carry + part still fits the budget.
    line_budget = max(1, budget - overlap - 1) if overlap > 0 else budget

    def emit() -> None:
        nonlocal cur, cur_len, prev_atomic
        body = "\n".join(cur).strip()
        if body:
            pieces.append(body)
            prev_atomic = last_atomic
        cur = []
        cur_len = 0

    def fits(head: str, part: str, atomic: bool) -> bool:
        return atomic or len(head) + len(part) + 1 <= budget

    for unit in _units(text):
        if not unit.text.strip() and not cur:
            continue
        if unit.text.strip() and not _continues_lead_in(unit):
            lead = ""  # the list/table the lead-in introduced has ended
        parts = (
            [unit.text] if unit.atomic or len(unit.text) <= line_budget
            else _hard_split(unit.text, line_budget)
        )
        for part in parts:
            if cur and cur_len + len(part) + 1 > budget:
                while cur and not cur[-1].strip():
                    cur.pop()  # trailing blank units carry nothing
                held = cur[-1] if cur and lead and lead_in_line(cur[-1]) == lead else ""
                if held and len(cur) > 1 and fits(held, part, unit.atomic):
                    cur.pop()  # the lead-in travels with what it introduces
                else:
                    held = ""
                emit()
                head = held if held and fits(held, part, unit.atomic) else (
                    lead if lead and fits(lead, part, unit.atomic) else "")
                carry = head or (
                    "" if (unit.atomic or prev_atomic or overlap <= 0 or not pieces)
                    else _overlap_tail(pieces[-1], overlap)
                )
                if carry and fits(carry, part, unit.atomic):
                    cur.append(carry)
                    cur_len = len(carry)
            sep = 1 if cur else 0
            cur.append(part)
            cur_len += len(part) + sep
            last_atomic = unit.atomic
        if unit.text.strip() and not unit.atomic:
            lead = lead_in_line(unit.text) or lead
    emit()
    return pieces


def chunk_sections(
    sections: list[Section], *, budget: int = CHUNK_BUDGET_CHARS,
    overlap: int = CHUNK_OVERLAP_CHARS,
) -> list[Chunk]:
    """Flatten sections into globally-ordered embeddable chunks (packing: R-8).

    WHICH sections share a chunk lives in :mod:`chunk_pack` — imported in-function
    because that module imports this splitter back (its rules are expressed in terms
    of the section ladder defined here).

    A chunk is cited by the section it is anchored to, so a kept-whole Điều cites
    ``… › Điều 5`` while an over-budget one still cites each ``… › Khoản n``. Every
    ``kb_section`` row survives either way — the FAQ binding key is
    ``(document_id, ord)`` (``faq_store.rebind_sections``), never a chunk — so packing
    a Điều moves no FAQ pointer and no citation address.
    """
    from .chunk_pack import pack_bodies

    chunks: list[Chunk] = []
    for body, anchor in pack_bodies(sections, budget=budget, overlap=overlap):
        chunks.append(Chunk(
            ord=len(chunks), section_ord=anchor.ord,
            section_path=anchor.section_path, text=body,
            page_from=anchor.page_from,
        ))
    return chunks


def split_document(
    text: str, *, budget: int = CHUNK_BUDGET_CHARS, overlap: int = CHUNK_OVERLAP_CHARS,
) -> tuple[list[Section], list[Chunk]]:
    """Convenience: :func:`split_sections` then :func:`chunk_sections`."""
    sections = split_sections(text)
    return sections, chunk_sections(sections, budget=budget, overlap=overlap)


__all__ = [
    "CHUNK_BUDGET_CHARS", "CHUNK_OVERLAP_CHARS", "PATH_SEPARATOR", "RANK_DIEU",
    "RANK_PHU_LUC", "Chunk", "Section", "chunk_section_text", "chunk_sections",
    "content_hash", "find_page_markers", "lead_in_line", "normalize_section_text",
    "split_document", "split_sections",
]
