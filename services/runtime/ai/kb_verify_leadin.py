"""Lead-in sentences: when an unmarked sentence only INTRODUCES the cited unit after it.

Harness component 3 (**Validation**). Split out of :mod:`kb_answer_verify` (500-LOC
budget); :func:`is_list_lead_in` and its layout vocabulary moved here verbatim and
are re-exported by the verifier under their old private names.

**Spec ``kb-learning-loop`` R-10 (new rule, :func:`inherits_citation`).** Historically
17 of 54 ``verify_failed`` turns of one tenant were ONE uncited sentence the salvage
refused to drop (``refused_dependency``): a framing sentence ("Anh chị làm theo các
bước sau nhé.") with the cited list or the cited sentence right after it. The colon
rule (:func:`is_list_lead_in`) only knew the ``…:`` shape. The new rule lets such a
sentence INHERIT the citation of the unit it introduces, under conditions that keep it
exactly as strong as a sentence carrying that marker itself:

1. **Shape** — it points forward: it is the last sentence of its line and the next
   line opens a list item or a table row, OR it contains a cataphoric phrase
   (:data:`CATAPHORA`: "như sau", "sau đây", "dưới đây");
2. **the introduced unit is cited** — the next sentence of the same line, or the
   block of following lines (bounded like the colon rule);
3. **attribution** — every figure it states is the item COUNT of that block or is in
   the chunks THAT UNIT cites (a stricter source than the verifier's union check);
4. **no claim of its own** — at most :data:`MAX_WORDS` words and no negation or
   exclusion word (:data:`NEGATION`); "không áp dụng cho thử việc" is a claim that
   must carry its own marker, never a borrowed one.

Anything else stays an uncited sentence and the salvage (:mod:`kb_verify_salvage`)
may drop it instead — whichever keeps every remaining claim verified.
"""
from __future__ import annotations

import re
from typing import Any, Sequence

from . import kb_number_grounding as numbers
from .kb_verify_text import CITATION_RE, parse_markers, strip_markers

#: Trailing decoration a lead-in may carry after its colon ("…như sau nè: ✨").
TRAILING_DECOR_RE = re.compile(r"[\s☀-➿\U0001F300-\U0001FAFF️]+$")

#: How many following lines a lead-in may introduce.
LEAD_IN_WINDOW = 8
LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+•]|\d{1,2}[.)]|[a-zđ][.)])\s+", re.IGNORECASE)
#: A Markdown table row the composer wrote (``| Cấp 4 | 200.000 |``).
TABLE_ROW_RE = re.compile(r"^\s*\|")

#: R-10 rule 1 — folded phrases that point FORWARD to what follows.
CATAPHORA: tuple[str, ...] = ("nhu sau", "sau day", "duoi day")
_CATAPHORA_RE = re.compile(r"\b(?:%s)\b" % "|".join(re.escape(c) for c in CATAPHORA))

#: R-10 rule 4 — folded words that make a sentence a claim (negation / exclusion).
NEGATION: tuple[str, ...] = (
    "khong", "chua", "chang", "cam", "loai tru", "ngoai tru", "tru khi",
)
_NEGATION_RE = re.compile(r"\b(?:%s)\b" % "|".join(re.escape(n) for n in NEGATION))

#: R-10 rule 4 — a framing sentence is short; a long one is saying something.
MAX_WORDS = 24


def _fold(text: str) -> str:
    from . import kb_scope

    return kb_scope.fold(text or "")


def _ends_with_colon(line: str) -> bool:
    return TRAILING_DECOR_RE.sub("", line.strip()).endswith(":")


def introduced_block(following: Sequence[str]) -> list[str]:
    """The lines a lead-in introduces: list items when the model uses them, otherwise
    the next few lines (bold headings, tables, "Tết: …" rows) up to the next lead-in."""
    block: list[str] = []
    for ln in following[:LEAD_IN_WINDOW]:
        if block and _ends_with_colon(ln) and not LIST_ITEM_RE.match(ln):
            break
        block.append(ln)
    return block


def _grounded(ids: set[int], by_id: dict[int, dict[str, Any]] | None) -> set[str]:
    if not by_id:
        return set()
    ids = ids & set(by_id)
    return numbers.passage_claim_set(" \n ".join(str(by_id[c].get("text") or "") for c in ids))


def is_list_lead_in(line: str, following: list[str],
                    by_id: dict[int, dict[str, Any]] | None = None) -> bool:
    """A line that only INTRODUCES the cited list after it ("…theo 2 cách sau:").

    Exempt from its own marker only when all hold, so the carve-out cannot launder
    a fact: it ends with a colon (decoration aside); the block that follows (list
    items, or the next line when there are none) carries a citation; and every
    figure it states is either the COUNT of those items ("2 cách", "03 trường hợp")
    or — when ``by_id`` is given — PROVEN to appear in the chunks THAT BLOCK cites
    (stricter attribution, not relaxation: check 3 already proved every figure is in
    the union of cited chunks). Measured 2026-10-11: 142/150 per-sentence rejections
    were this shape; count-only then refused the "one of N" idiom (3 of 6 fails).
    """
    head = TRAILING_DECOR_RE.sub("", line.strip())
    if not head.endswith(":"):
        return False
    block = introduced_block(following)
    if not block or not any(CITATION_RE.search(ln) for ln in block):
        return False
    items = sum(1 for ln in block if LIST_ITEM_RE.match(ln))
    allowed = {str(items), f"{items:02d}"} if items else set()
    figures = numbers.claim_set(strip_markers(head))  # a marker id is never a figure
    if figures <= allowed:
        return True
    if by_id is None:
        return False
    ids = {cid for ln in block for cid in parse_markers(ln)}
    return figures <= (allowed | _grounded(ids, by_id))


def negates(text: str) -> bool:
    """Does ``text`` carry a negation/exclusion word (:data:`NEGATION`)? Shared with
    the partial-answer gap check (:mod:`kb_answer_partial`) — one vocabulary."""
    return bool(_NEGATION_RE.search(_fold(strip_markers(text))))


def framing_only(sentence: str) -> bool:
    """R-10 rule 4: short, and no negation/exclusion word — states no claim of its own."""
    return len(_fold(strip_markers(sentence)).split()) <= MAX_WORDS and not negates(sentence)


def points_forward(sentence: str) -> bool:
    """R-10 rule 1 (phrase leg): a cataphoric phrase ("như sau", "sau đây")."""
    return bool(_CATAPHORA_RE.search(_fold(sentence)))


def inherits_citation(
    sentence: str, *, rest_of_line: Sequence[str], following: Sequence[str],
    by_id: dict[int, dict[str, Any]] | None,
) -> bool:
    """May this UNCITED sentence borrow the citation of the unit it introduces?

    ``rest_of_line`` are the sentences after it on its line, ``following`` the
    non-blank lines after its line. See the module docstring for the four rules;
    every one must hold, so a ``False`` keeps today's verdict (uncited)."""
    if not framing_only(sentence):
        return False
    items = 0
    if rest_of_line:  # the unit is the next sentence of the same line
        if not points_forward(sentence):
            return False
        ids = set(parse_markers(rest_of_line[0]))
    else:  # the unit is the block of lines after this one
        block = introduced_block(list(following))
        if not block:
            return False
        opens_block = bool(LIST_ITEM_RE.match(block[0]) or TABLE_ROW_RE.match(block[0]))
        if not (opens_block or points_forward(sentence)):
            return False
        ids = {cid for ln in block for cid in parse_markers(ln)}
        items = sum(1 for ln in block if LIST_ITEM_RE.match(ln))
    if not ids:
        return False
    figures = numbers.claim_set(strip_markers(sentence))
    allowed = {str(items), f"{items:02d}"} if items else set()
    return figures <= (allowed | _grounded(ids, by_id))


def introduces_block(sentence: str, following: Sequence[str]) -> bool:
    """Shape only (rule 1, block leg): a line-final sentence whose next line opens a
    list item / table row, or ends with a colon. Read by the salvage: such a sentence
    leans on nothing, so dropping it cannot orphan a condition — its items still
    carry their own markers."""
    block = introduced_block(list(following))
    if not block:
        return False
    return (_ends_with_colon(sentence) or bool(LIST_ITEM_RE.match(block[0]))
            or bool(TABLE_ROW_RE.match(block[0])))


__all__ = [
    "CATAPHORA", "LEAD_IN_WINDOW", "LIST_ITEM_RE", "MAX_WORDS", "NEGATION",
    "TABLE_ROW_RE", "TRAILING_DECOR_RE", "framing_only", "inherits_citation",
    "introduced_block", "introduces_block", "is_list_lead_in", "negates",
    "points_forward",
]
