"""What counts as FAQ-sheet scaffolding — the pure rules behind :mod:`faq_clean`.

Split out of ``faq_clean.py`` (which had reached its 500-LOC budget, §6.2) with
**no behaviour change**: this module holds the pattern data and the pure,
side-effect-free classifiers/strippers, while ``faq_clean`` keeps the orchestration
(``clean_faq_answer`` / ``clean_answer_spans`` / ``clean_proposal``), the T1-demotion
policy, the backfill and the CLI. ``faq_clean`` re-exports every public name here,
so ``faq_clean.CLASS_LABEL`` / ``faq_clean.fold_label`` keep working for its callers
(``faq_publish``, ``faq_promote``, ``faq_gen``, the tests).

Nothing here does I/O, and nothing imports from the rest of the package: the eval
harness borrows :func:`salutation_span` so the dialog scorer and the publish gate
share ONE definition of "this is a greeting, not an answer" (§6.4 DRY) rather than
each growing its own regex.

**Every rule cuts a PREFIX or a SUFFIX only.** That is what makes the cleaned body a
contiguous substring of its input by construction — the property R-24 condition 1
proves about a verbatim T1 extract. ``faq_clean.clean_faq_answer`` asserts it rather
than trusting it.

Four removable classes, each demanding positive evidence of being scaffolding:

:data:`CLASS_LABEL`
    A leading ``- TRẢ LỜI:``-style label whose WHOLE text (minus a trailing
    parenthetical) folds to one of :data:`ANSWER_LABELS`. Exact match, so
    ``Anh/Chị: …`` and ``ASM: …`` survive.
:data:`CLASS_SALUTATION`
    A leading greeting clause — ``(xin|kính)? chào`` + addressees + optional
    punctuation — that states no fact. The same family of defect as
    :data:`CLASS_LEADIN` ("a fact-free leading line"), but a greeting usually SHARES
    its line with the fact (``Chào Anh/Chị! Ngày nghỉ phép…``), so it is matched as a
    clause instead of a line. See :func:`salutation_span`.
:data:`CLASS_LEADIN`
    A first LINE that states no fact: ends with ``:``, holds no digit, and carries a
    politeness/self-reference marker. Requiring the marker is what keeps ``… bao
    gồm:`` and any line carrying a number safe (verified against live data).
:data:`CLASS_SIGNOFF`
    A trailing line/sentence that is purely a sign-off: short and digit-free.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Callable

CLASS_LABEL = "label"
CLASS_LEADIN = "leadin"
CLASS_SALUTATION = "salutation"
CLASS_SIGNOFF = "signoff"

#: Folded answer labels: a leading "<label>:" whose WHOLE text folds to one of these
#: is sheet scaffolding, not content.
ANSWER_LABELS = ("tra loi", "cau tra loi", "dap an", "tl", "a")

#: Folded politeness markers that make a colon-terminated, digit-free first line a
#: LEAD-IN rather than a sentence introducing facts.
LEADIN_MARKERS = (
    "xin tra loi", "xin phep tra loi", "xin duoc tra loi", "tra loi anh chi",
    "ve van de", "ve viec", "chao anh", "chao chi", "kinh chao", "xin chao",
)

#: Folded assistant self-references: such a first line is a lead-in ("Tím xin trả
#: lời anh chị … ạ:").
LEADIN_SELF_REFS = ("tim", "em", "da", "minh")

#: Folded sign-off openings. A trailing line/sentence STARTING with one of these,
#: short and digit-free, carries no fact.
SIGNOFF_MARKERS = (
    "tran trong", "cam on anh", "cam on chi", "cam on cac anh", "cam on cac chi",
    "xin cam on", "cam on quy", "than ai", "chuc anh", "chuc chi",
)

#: Folded words that may stand in front of the greeting verb ("Xin chào…").
SALUTATION_PREFIXES = ("xin", "kinh")
#: The greeting verb itself (folded). Only ``chào`` — "chào mừng" is NOT a greeting
#: to the reader, and it is excluded for free because ``mung`` is not an addressee.
SALUTATION_GREETINGS = ("chao",)
#: Closed set of folded addressee words a greeting may be aimed at. A slash form is
#: split (``anh/chi`` → ``anh`` + ``chi``), so "Chào Anh/Chị", "Chào Anh/ Chị" and
#: the diacritic-less "Chào Anh/Chi" all match the same way. Deliberately excludes
#: ``em`` (the assistant's SELF-reference, R-32) and any content word: the set is the
#: whole safety guard, since a greeting that reaches no addressee is not stripped.
SALUTATION_ADDRESSEES = ("anh", "chi", "ban", "cac", "quy", "moi", "nguoi", "ca")
#: A greeting longer than this is prose, not a salutation. "Xin chào quý Anh/Chị,"
#: is 4 words; 6 leaves room for "Kính chào các Anh Chị," without reaching into a
#: sentence.
MAX_SALUTATION_WORDS = 6

#: A sign-off longer than this is prose that may carry a fact — left alone.
MAX_SIGNOFF_WORDS = 12
#: Ceiling on the repeat-until-stable passes (stacked artefacts: label + salutation
#: + lead-in, two sign-offs). One pass removes at most one artefact, so the bound is
#: "one per class, plus one for a second sign-off". A loop over untrusted text always
#: gets a bound.
MAX_PASSES = 5

_DIGIT = re.compile(r"\d")
_PARENTHETICAL = re.compile(r"\s*\([^)]*\)\s*$")
#: ``- TRẢ LỜI (cập nhật 30/09/2026): `` — bullet + label + colon, never crossing a
#: newline. ``cut`` is the exact prefix removed, so contiguity is preserved.
_LABEL_PREFIX = re.compile(
    r"^(?P<cut>[-*\u2022\u2013\u2014]?[ \t]*(?P<label>[^:\n]{1,80}?)[ \t]*:[ \t]*)")
#: One sentence unit, terminator included — locates the FINAL sentence so a sign-off
#: is cut as a suffix (``"… 12 ngày. Cảm ơn anh chị."``).
_SENTENCE_UNIT = re.compile(r"[^.!?…;\n]+[.!?…;]*")
_BULLET_PREFIX = re.compile(r"^[-*\u2022\u2013\u2014]?[ \t]*")
_WORD = re.compile(r"\S+")
#: Punctuation that may close a salutation token or follow the clause.
_SALUTATION_PUNCT = "!,.;:/-\u2013\u2014 \t"
_SALUTATION_TAIL = re.compile(r"^[!,.;:\u2013\u2014\s]*")

#: ``(body, allow_empty) -> (body, removed_or_None)``.
Stripper = Callable[..., "tuple[str, str | None]"]


def fold_label(text: str) -> str:
    """Diacritic-free, case-folded form of ``text`` — the label-matching surface.

    Canonical home for "what counts as an answer label": :func:`faq_gen._fold_label`
    delegates here so the sheet-row RECOGNISER and the publish-time STRIPPER can
    never drift apart (code-health §6.4, one definition).
    """
    swapped = (text or "").replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", swapped)
    return "".join(c for c in decomposed
                   if unicodedata.category(c) != "Mn").casefold().strip()


def removed_kind(item: str) -> str:
    """The bounded class of a removal record — ``"label:- TRẢ LỜI:"`` → ``"label"``.

    Mirrors :func:`services.runtime.ai.kb_tone.issue_kind`: only the kind is ever
    safe to use as a metric label or a report key.
    """
    return (item or "").split(":", 1)[0]


def word_count(text: str) -> int:
    return len([t for t in (text or "").split() if t])


# Each ``strip_*`` cuts ONE artefact and returns ``(body, removed_or_None)``.
# ``allow_empty`` lets the result be empty — passed True only when the caller still
# has other spans to serve, so a span that is nothing but "- TRẢ LỜI:" / "Trân
# trọng." can be dropped. For a whole answer it stays False: cleaning an answer down
# to nothing would serve the employee silence instead of a verified extract.


def strip_label(body: str, *, allow_empty: bool = False) -> tuple[str, str | None]:
    """Remove a leading answer label."""
    match = _LABEL_PREFIX.match(body)
    if match is None:
        return body, None
    label = _PARENTHETICAL.sub("", match.group("label"))
    if fold_label(label) not in ANSWER_LABELS:
        return body, None
    rest = body[match.end("cut"):]
    if not rest.strip() and not allow_empty:
        return body, None  # the label is all there is — removing it empties the answer
    return rest, match.group("cut")


def _addressee(token: str) -> bool:
    """Is one folded token an addressee word (slash forms split)?"""
    core = token.strip(_SALUTATION_PUNCT)
    parts = [part for part in core.split("/") if part]
    return bool(parts) and all(part in SALUTATION_ADDRESSEES for part in parts)


def salutation_span(text: str) -> int:
    """Length of the leading salutation clause in ``text`` — ``0`` when there is none.

    ``text[:salutation_span(text)]`` is the greeting, so the remainder stays a
    contiguous substring of the input. The clause is matched as
    ``[bullet] (xin|kính)? chào <addressee>+ [punctuation]`` over the FIRST line only,
    which is why it works whether the greeting owns its line or shares it with the
    fact (``Chào Anh/Chị! Ngày nghỉ phép…`` → ``Ngày nghỉ phép…``): the clause ends at
    the last addressee word, not at a punctuation mark that may be absent (6 live rows
    read ``Chào Anh/Chị Mục tiêu…`` with no separator at all).

    Three guards keep it off content, and ALL of them are about the matched clause,
    never about the rest of the line — the fact behind the greeting is allowed to
    carry digits and length:

    * at least one addressee is reached ⇒ ``Chào mừng ngày 8/3…`` is not a
      salutation, because ``mừng`` is not in :data:`SALUTATION_ADDRESSEES`;
    * the clause holds no digit (belt-and-braces for a future addressee word);
    * the clause is at most :data:`MAX_SALUTATION_WORDS` words long.
    """
    head = (text or "").split("\n", 1)[0]
    start = _BULLET_PREFIX.match(head).end()
    tokens = [(m.start(), m.end(), fold_label(m.group()))
              for m in _WORD.finditer(head, start)][:MAX_SALUTATION_WORDS + 1]
    index = 0
    if index < len(tokens) and tokens[index][2].strip(_SALUTATION_PUNCT) in \
            SALUTATION_PREFIXES:
        index += 1
    if index >= len(tokens) or \
            tokens[index][2].strip(_SALUTATION_PUNCT) not in SALUTATION_GREETINGS:
        return 0
    index += 1
    end = 0
    while index < len(tokens) and _addressee(tokens[index][2]):
        end = tokens[index][1]
        closed = tokens[index][2][-1:] in "!,.;:"
        index += 1
        if closed:
            break  # punctuation closes the greeting — do not reach further
    if not end:
        return 0  # a greeting aimed at nobody is a content word, not a salutation
    clause = head[:end]
    if _DIGIT.search(clause) or word_count(clause) > MAX_SALUTATION_WORDS:
        return 0
    return end + _SALUTATION_TAIL.match(head[end:]).end()


def strip_salutation(body: str, *,
                     allow_empty: bool = False) -> tuple[str, str | None]:
    """Remove a leading, fact-free salutation CLAUSE (may share its line)."""
    end = salutation_span(body)
    if not end:
        return body, None
    rest = body[end:]
    if not rest.strip() and not allow_empty:
        return body, None  # the greeting is all there is
    return rest, body[:end].strip()


def is_leadin(line: str) -> bool:
    """True when ``line`` is a politeness lead-in that states no fact."""
    stripped = line.strip()
    if not stripped.endswith(":") or _DIGIT.search(stripped):
        return False
    folded = fold_label(stripped)
    if any(marker in folded for marker in LEADIN_MARKERS):
        return True
    first = folded.split(" ", 1)[0].strip(",.!:;") if folded else ""
    return first in LEADIN_SELF_REFS


def strip_leadin(body: str, *, allow_empty: bool = False) -> tuple[str, str | None]:
    """Remove a leading lead-in LINE."""
    head, sep, rest = body.partition("\n")
    if not is_leadin(head):
        return body, None
    if not sep or not rest.strip():
        return ("", head.strip()) if allow_empty and is_leadin(body) else (body, None)
    return rest, head.strip()


def is_signoff(fragment: str) -> bool:
    """True when ``fragment`` is a pure sign-off (short, digit-free, no fact)."""
    stripped = fragment.strip().strip("-*\u2022 \t")
    if not stripped or _DIGIT.search(stripped) or \
            word_count(stripped) > MAX_SIGNOFF_WORDS:
        return False
    folded = fold_label(stripped)
    return any(folded.startswith(marker) for marker in SIGNOFF_MARKERS)


def strip_signoff(body: str, *, allow_empty: bool = False) -> tuple[str, str | None]:
    """Remove ONE trailing sign-off (whole line first, then final sentence)."""
    head, sep, tail = body.rpartition("\n")
    if sep and is_signoff(tail) and (head.strip() or allow_empty):
        return head, tail.strip()
    units = [m for m in _SENTENCE_UNIT.finditer(body) if m.group().strip()]
    if units:
        last = units[-1]
        kept = body[:last.start()]
        if is_signoff(last.group()) and (kept.strip() or allow_empty):
            return kept, last.group().strip()
    return body, None


#: Prefix rules, in application order. The ORDER lives here only: label first (it
#: can sit in front of a greeting), then the greeting, then what is left of the
#: line. Both ``clean_faq_answer`` and ``clean_answer_spans`` iterate this tuple, so
#: adding a class cannot make the whole-answer and the per-span paths disagree.
LEADING_RULES: tuple[tuple[str, Stripper], ...] = (
    (CLASS_LABEL, strip_label),
    (CLASS_SALUTATION, strip_salutation),
    (CLASS_LEADIN, strip_leadin),
)
#: Suffix rules, in application order.
TRAILING_RULES: tuple[tuple[str, Stripper], ...] = ((CLASS_SIGNOFF, strip_signoff),)
#: Every rule — what the repeat-until-stable pass over a whole answer walks.
ALL_RULES: tuple[tuple[str, Stripper], ...] = (*LEADING_RULES, *TRAILING_RULES)


__all__ = [
    "ALL_RULES", "ANSWER_LABELS", "CLASS_LABEL", "CLASS_LEADIN", "CLASS_SALUTATION",
    "CLASS_SIGNOFF", "LEADING_RULES", "LEADIN_MARKERS", "LEADIN_SELF_REFS",
    "MAX_PASSES", "MAX_SALUTATION_WORDS", "MAX_SIGNOFF_WORDS", "SALUTATION_ADDRESSEES",
    "SALUTATION_GREETINGS", "SALUTATION_PREFIXES", "SIGNOFF_MARKERS", "Stripper",
    "TRAILING_RULES", "fold_label", "is_leadin", "is_signoff", "removed_kind",
    "salutation_span", "strip_label", "strip_leadin", "strip_salutation",
    "strip_signoff", "word_count",
]
