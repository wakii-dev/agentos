"""Deterministic text checks on a generated FAQ (spec kb-faq-admin-restore R-3, RCA F-6).

Harness component **Validation**. Two questions the v2 gate never asked (RCA §2.3,
``faq_gate.py:64-77``) and that a weaker proposer gets wrong:

* :func:`is_heading_only` — does the answer carry information, or is it only a heading /
  lead-in such as ``"Đối với CBNV level 2:"`` (v3 doc 308, FAQ 3998 / 4003)?
* :func:`missing_qualifiers` — the heading chain or lead-in above the answer names a
  qualifier (a rank such as ``level 2``, an audience such as ``thử việc``, a business unit)
  that the question dropped, so a level-4 employee would be served the level-2 rule
  (FAQ 3999).

Both are PURE functions over strings — no LLM, no DB. They live here, not in
``faq_gate``, so the publish gate and the FAQ golden (``ai/eval/kb_faq_golden_score``)
import the SAME detector and can never measure "self-contained" differently (spec
§Design-3/4, DRY).

The vocabulary is DATA (``faq_qualifier.fixture.json``) plus the label/alias needles of
the tenant's visible ``kb_scope`` rows; there is no per-document or per-case regex here.
Folding is the one authority :func:`services.runtime.ai.kb_scope.fold` (lower-case, no
diacritics, ``đ``→``d``), the same fold scope matching and the attribute registry use.
"""
from __future__ import annotations

import functools
import json
import pathlib
import re
from dataclasses import dataclass
from typing import Any, Sequence

from services.runtime.ai.kb_scope import fold

#: Tracked vocabulary fixture — shipped with the code, read once (the
#: ``attribute_registry.fixture.json`` pattern). A broken fixture fails LOUD: a silently
#: empty vocabulary would turn the qualifier check off without anyone noticing.
FIXTURE_PATH = pathlib.Path(__file__).with_name("faq_qualifier.fixture.json")

#: Category under which business-unit names (``kb_scope`` needles) are reported.
SCOPE_CATEGORY = "scope"

_WORD = re.compile(r"\w+", re.UNICODE)
#: Leading list/heading furniture that does not change what a line SAYS:
#: ``## ``, ``1. ``, ``a) ``, ``- ``, ``• ``.
_LEAD_FURNITURE = re.compile(r"^(?:#{1,6}\s*|[-*•–—]\s*|(?:\d{1,3}|[a-zđ])[.)]\s+)+")
_EDGE_PUNCT = " \t.:;,!?…：-–—()[]\"'“”"
_COLON_ENDINGS = (":", "：")


@dataclass(frozen=True)
class _Group:
    key: str
    label: str
    category: str
    pattern: re.Pattern[str]


@functools.lru_cache(maxsize=1)
def load_vocabulary() -> tuple[tuple[_Group, ...], tuple[_Group, ...]]:
    """``(numbered, terms)`` compiled from the fixture. Fail-loud on a malformed file."""
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    numbered_raw, terms_raw = data.get("numbered"), data.get("terms")
    if not isinstance(numbered_raw, list) or not isinstance(terms_raw, list) or not (
            numbered_raw or terms_raw):
        raise ValueError(f"qualifier fixture {FIXTURE_PATH} needs 'numbered' and 'terms' lists")

    def alternation(forms: Any, key: str) -> str:
        folded = sorted({fold(str(f)) for f in forms or () if fold(str(f))}, key=len, reverse=True)
        if not folded:
            raise ValueError(f"qualifier fixture {FIXTURE_PATH}: group {key!r} has no forms")
        return "|".join(r"\s+".join(map(re.escape, f.split(" "))) for f in folded)

    numbered = tuple(
        _Group(str(g["key"]), str(g.get("label") or g["key"]), str(g["key"]),
               re.compile(r"(?<!\w)(?:" + alternation(g.get("forms"), g["key"])
                          + r")\s*\.?\s*(\d{1,3})(?!\d)"))
        for g in numbered_raw)
    terms = tuple(
        _Group(str(g["key"]), str(g.get("label") or g["key"]),
               str(g.get("category") or g["key"]),
               re.compile(r"(?<!\w)(?:" + alternation(g.get("forms"), g["key"]) + r")(?!\w)"))
        for g in terms_raw)
    return numbered, terms


def _min_words_setting() -> int:
    from ..kb_settings_store import effective  # DB override → code seed (R-3: data, not a constant)

    return int(effective("kb.faq.answer_min_words"))


def _line_key(line: str) -> str:
    """What a line SAYS, independent of list furniture, case, diacritics and edge punctuation."""
    text = fold(line)
    text = _LEAD_FURNITURE.sub("", text).strip(_EDGE_PUNCT)
    return " ".join(text.split())


def _is_bare_lead_in(text: str) -> bool:
    """``…:`` that introduces content without carrying any. A line shaped
    ``"<label>: <content> …:"`` is NOT bare — its content follows an inner colon
    (v2 FAQ 737: ``"Đối tượng áp dụng: CBNV nữ có … theo quy định:"``)."""
    if not text.endswith(_COLON_ENDINGS):
        return False
    body = text.rstrip("".join(_COLON_ENDINGS)).strip()
    inner = re.split(r"[:：]", body, maxsplit=1)
    return len(inner) < 2 or len(_WORD.findall(inner[1])) < 2


def _line_is_heading_only(line: str, context_keys: set[str]) -> bool:
    text = " ".join(line.split())
    if not text:
        return True  # a blank line adds nothing; the other lines decide
    if _is_bare_lead_in(text):
        return True
    key = _line_key(text)
    return bool(key) and key in context_keys


def is_heading_only(answer: str, *, context_lines: Sequence[str] = (),
                    min_words: int | None = None) -> bool:
    """``True`` when ``answer`` carries no information of its own (R-3 ``answer_heading_only``).

    An answer is heading-only when EVERY one of its lines (the spans, as
    ``faq_store.answer_from_spans`` joins them) is either a BARE lead-in ending in ``:``
    (no ``label: content`` inside) or the very text of a heading / lead-in line in
    ``context_lines`` — OR when the whole answer has fewer than ``min_words`` words
    (``None`` ⇒ the ``kb.faq.answer_min_words`` setting), unless ``context_lines`` holds a
    lead-in the answer is listed under (then it is an enumerated value, not a label).
    An empty answer is NOT reported here: ``answer_empty`` already owns that verdict.

    ``context_lines`` should hold heading-SHAPED lines only (headings, ``:`` lead-ins): a
    bare clause line such as ``"1. Nhân viên được nghỉ 12 ngày."`` is content, and an
    answer equal to it is a real answer.
    """
    body = str(answer or "").strip()
    if not body:
        return False
    keys = {k for k in (_line_key(c) for c in context_lines or ()) if k}
    lines = [ln for ln in body.splitlines() if ln.strip()]
    if all(_line_is_heading_only(ln, keys) for ln in lines):
        return True
    # A value LISTED under a lead-in ("… bao gồm:" → "iPhone", v2 FAQ 1047) is content
    # however short: the word minimum only judges an answer that stands on its own.
    if any(_is_bare_lead_in(" ".join(str(c).split())) for c in context_lines or ()):
        return False
    limit = _min_words_setting() if min_words is None else int(min_words)
    return len(_WORD.findall(body)) < limit


def qualifiers_of(text: str, *, scopes: Sequence[Any] = ()) -> dict[str, dict[str, str]]:
    """``{category: {value: label}}`` named in ``text`` — ranks, audience terms, units.

    ``value`` is comparable across texts (``"2"`` for any rank word followed by 2, the group
    key for a term, the scope id for a business unit); ``label`` is what a reviewer reads.
    """
    haystack = fold(text)
    found: dict[str, dict[str, str]] = {}
    if not haystack:
        return found
    numbered, terms = load_vocabulary()
    for group in numbered:
        for m in group.pattern.finditer(haystack):
            number = str(int(m.group(1)))
            found.setdefault(group.category, {})[number] = f"{group.label} {number}"
    for group in terms:
        if group.pattern.search(haystack):
            found.setdefault(group.category, {})[group.key] = group.label
    if scopes:
        from services.runtime.ai.kb_scope import match_explicit_scopes

        for scope in match_explicit_scopes(text, scopes):
            found.setdefault(SCOPE_CATEGORY, {})[str(scope.id)] = str(scope.label)
    return found


def missing_qualifiers(question: str, context: str, *, scopes: Sequence[Any] = ()) -> list[str]:
    """Qualifiers ``context`` names that ``question`` does not (R-3 ``question_missing_qualifier``).

    ``context`` is the heading chain + lead-in(s) above the answer (one per line). For each
    qualifier CATEGORY the context names, the question must name at least one of the same
    values — or, when the context names two or more values of that category (an
    enumeration / range such as ``cấp 1 đến cấp 5``), any value of that category.
    ``scopes`` (``kb_scope.ScopeRow``) adds the business units the tenant can see.

    Returns the missing labels, sorted (deterministic), ``[]`` when the question is complete.
    """
    wanted = qualifiers_of(context, scopes=scopes)
    if not wanted:
        return []
    have = qualifiers_of(question, scopes=scopes)
    missing: list[str] = []
    for category, values in wanted.items():
        asked = have.get(category, {})
        if set(values) & set(asked):
            continue
        if len(values) >= 2 and asked:
            continue
        missing.extend(values.values())
    return sorted(set(missing))


# ── R-4 v2: do two questions ask about the same thing? ─────────────────────────

_WORDS = re.compile(r"\w+", re.UNICODE)


@functools.lru_cache(maxsize=1)
def _number_words() -> frozenset[str]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    words = (data.get("question_number_words") or {}).get("words") or []
    return frozenset(_word_set(" ".join(map(str, words))))


def _is_selector(word: str) -> bool:
    """A number — digits or a spelled-out number/ordinal (fixture data)."""
    return any(c.isdigit() for c in word) or word in _number_words()


@functools.lru_cache(maxsize=1)
def _template_words() -> frozenset[str]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    words = (data.get("question_template_words") or {}).get("words")
    if not isinstance(words, list) or not words:
        raise ValueError(f"qualifier fixture {FIXTURE_PATH} needs question_template_words.words")
    return frozenset(_word_set(" ".join(map(str, words))))


def _word_set(text: str) -> set[str]:
    """Lower-cased NFC words WITH diacritics: folding would merge "thuốc" (medicine) and
    "thuộc" (belongs to), which a subject comparison must keep apart."""
    import unicodedata

    return set(_WORDS.findall(unicodedata.normalize("NFC", str(text or "")).casefold()))


def document_words(document_text: str) -> frozenset[str]:
    """The words of the source document — compute once per document, pass to
    :func:`distinct_subjects`."""
    return frozenset(_word_set(document_text))


def subject_terms(question: str) -> set[str]:
    """The words of ``question`` that can name its subject (template words removed)."""
    return _word_set(question) - _template_words()


def distinct_subjects(question_a: str, question_b: str,
                      document: frozenset[str] | None = None) -> list[str]:
    """Words that make the two questions ask about DIFFERENT things (R-4 v2) — ``[]`` when
    they ask the same thing.

    A word counts when it names part of the subject (not a template word), occurs in the
    source document (``document``; ``None`` ⇒ no source to check against — a number always
    counts) and is missing
    from the OTHER question. One such word on EITHER side is enough: "Thuốc nhỏ mắt …"
    vs "Siro kháng sinh …" (two products the policy lists), "Phó giám đốc …" vs
    "Giám đốc …", "… khi đơn chưa thanh toán" vs "… đã thanh toán". The asymmetry is on
    purpose: wrongly holding a distinct FAQ withdraws an answer from chat, wrongly keeping
    a reworded twin only serves one FAQ twice (the v2 behaviour). Sorted, deterministic."""
    a, b = subject_terms(question_a), subject_terms(question_b)
    only = (a - b) | (b - a)
    if document is not None:
        # A number is a selector on its own ("dòng 17" vs "dòng 13", "thứ hai" vs "thứ nhất"):
        # a table row or level is often referenced by a position the text never spells.
        only = {w for w in only if w in document or _is_selector(w)}
    return sorted(only)


__all__ = ["FIXTURE_PATH", "SCOPE_CATEGORY", "distinct_subjects", "document_words",
           "is_heading_only", "load_vocabulary", "missing_qualifiers", "qualifiers_of",
           "subject_terms"]
