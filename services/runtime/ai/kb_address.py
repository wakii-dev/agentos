"""R-9 — the reader is addressed as "anh chị", and ONLY the address changes.

B 2026-10-18: *every* reply speaks in Tím's voice now, including a T1 FAQ answer
served verbatim — which supersedes R-32's "a published FAQ answer is never
edited" **for the reader-address words alone**. The measured reason: the golden CI
run scored 0.9348 / 0.9662 strict but the dialog gate failed ``body_voice_hard``
12/24, because R-2 started serving curated FAQ bodies at T1 and those bodies
address the employee as "bạn" / "Anh/Chị".

**The harness, not the model** (``.kiro/steering/rules.md`` §0): not a prompt
asking the model to rephrase, nor an LLM rewrite of 3 038 published answers, but a
pure function with a **checked invariant** — a rewrite is accepted only when it
provably touched nothing but the address spans, so the voice can never cost the
employee a correct figure. The contract :mod:`kb_cell_coords` holds for
spreadsheet coordinates, applied to pronouns.

What it rewrites (census of the 3 038 published CI answers, 2026-10-18):

* **(a) second-person "bạn" / "các bạn"** — 114 occurrences across 84 answers
  ("Bạn cần truy cập…"), plus 2 "các bạn". Skipped where "bạn" is NOT the reader:
  the lexical compounds (:data:`kb_tone.PRONOUN_EXCEPTIONS` — "bạn bè", "bạn đời")
  and the third-person / noun contexts (:data:`kb_tone.PRONOUN_NOT_ADDRESS` —
  "bạn ấy", "bạn nữ", "một bạn nhân viên", "các bạn sinh viên"), both IMPORTED,
  never copied, so the lint and the rewriter share one vocabulary.
* **(b) the slash form "anh/chị"** — 315 occurrences across 155 answers
  ("nhờ anh/chị lưu ý"). NOT in a slash chain ("Anh/Chị/Em ruột" is a KINSHIP row
  in a document checklist and rewriting it corrupts the policy) and not before a
  kinship qualifier ("Anh/Chị ruột" — :data:`kb_tone.KINSHIP_QUALIFIERS`), where
  the slash is an alternation between two relatives, not an address.

What it never rewrites, on purpose: **"tôi" / "chúng tôi" / "quý khách" /
"quý vị"** are genuinely ambiguous in this corpus — a UI label the employee must
click ("Vào mục Yêu cầu của tôi"), a pledge quoted verbatim, HR speaking as "we".
A machine cannot tell those from an address, so they are reported in
:attr:`AddressResult.skipped_ambiguous` and counted for HR to fix in the SOURCE
data. "anh" / "chị" / "em" standing alone are kinship or a name ("anh Tú kế
toán") and are left as written — and so is anything the author **quoted** (a
quoted, back-ticked or bracketed run is a UI label, a title or a citation the
employee must match character for character) or anything inside a URL, an e-mail
address or a ``[c:id]`` marker.

Three properties the callers rely on:

**Pure** — no model, no clock, no I/O; the return value is a function of
``(text, address)`` alone. (The two counters are observability, like
:data:`kb_cell_coords.CELL_COORDS`; they do not influence the result.)

**Idempotent** — the output contains no "bạn" and no "anh/chị", so
``normalize_address(normalize_address(x).text).text == normalize_address(x).text``.
That is what lets the cached frame-less body (:func:`kb_answer_cache.cache_write`)
be re-normalised on replay without drifting.

**Prefix-stable at streamed cuts** — *every* window this module reads is
single-line (:data:`_H`) and *every* decision (candidate, skip, casing) is taken
from text at or before the match, so a verified prefix and the whole answer
classify a candidate identically. A cut lands only after a newline or a sentence
terminator (:func:`kb_answer_verify.stable_boundary`), which no window can
contain, so normalising a verified prefix yields exactly the prefix of the full
normalisation — what keeps the progressive streamer's preview byte-identical to
``done.reply`` (:mod:`kb_answer_progressive`).

One known limitation, in the safe direction: the patterns are composed (NFC)
Vietnamese, so a body in NFD ("bạn" as ``b`` + ``a`` + U+0323 + ``n``) matches
nothing and comes back untouched rather than half-rewritten — combining marks sit
inside :data:`kb_tone.WORD_CHARS`, so no boundary can open mid-grapheme.

Harness mapping: a **Validation** pass at the output boundary (it certifies its
own rewrite and fails loud by reverting), serving the **Security/Governance**
rule that the persona owns the voice (§4.7).
"""
from __future__ import annotations

import logging
import re
from collections import Counter as Multiset
from dataclasses import dataclass
from typing import NamedTuple

from . import metrics as _ai_metrics

from . import kb_persona as persona
from .kb_tone import (
    KINSHIP_QUALIFIERS, PRONOUN_EXCEPTIONS, PRONOUN_NOT_ADDRESS, WORD_CHARS,
)

logger = logging.getLogger("agentos.runtime.ai.kb_address")

#: How often the address pass ran, by what it did. Bounded labels: ``rewritten``,
#: ``unchanged`` (the healthy steady state once HR has cleaned the source),
#: ``reverted`` (the invariant refused the rewrite; must stay flat at zero — a
#: canary for a defect in THIS module, not a workload signal).
ADDRESS_PASS = _ai_metrics.KB_ADDRESS_PASS  # declared once in ai/metrics.py (T-3)

#: Vocabulary entries found and deliberately LEFT in place, by word. ``toi`` /
#: ``chung_toi`` / ``quy_khach`` / ``quy_vi`` is a DATA defect for HR (a published
#: answer speaking as "tôi"); ``ban_not_address`` is a "bạn" read as third person /
#: a noun (:data:`kb_tone.PRONOUN_NOT_ADDRESS`), a sentence a human may want to
#: reword. Neither is a code defect, hence a series separate from
#: :data:`ADDRESS_PASS`. Labels: :data:`_AMBIGUOUS_LABELS` (fixed, ASCII).
ADDRESS_AMBIGUOUS = _ai_metrics.KB_ADDRESS_AMBIGUOUS  # declared once in ai/metrics.py (T-3)

OUTCOME_REWRITTEN = "rewritten"
OUTCOME_UNCHANGED = "unchanged"
OUTCOME_REVERTED = "reverted"

# ── rule data ────────────────────────────────────────────────────────────────

#: Whole-word boundaries, Vietnamese letters included — the SAME class
#: :func:`kb_tone._standalone` matches with (imported, so the two can never
#: disagree about where a word ends). Without it "bạn" would match inside a
#: longer token and "anh" inside "anh/chị" lookarounds would misfire.
_LEFT = rf"(?<![{WORD_CHARS}])"
_RIGHT = rf"(?![{WORD_CHARS}])"

#: Horizontal whitespace ONLY — never a newline. Every window here (the optional
#: "các", the slash, a compound's inner gap, a kinship qualifier) is single-line,
#: which turns prefix stability into a THEOREM: a cut lands only after a newline
#: or a terminator + space, and no single-line window can contain either. A
#: line-wrapped form ("các\nbạn", "anh /\nchị") is therefore not matched across
#: the break — a tone miss, the safe side; matching it would make the streamed
#: preview diverge from ``done.reply`` and garble the batch slice.
_H = r"[^\S\n]"

#: (a) second person. ``các`` is part of the match so "các bạn" is replaced ONCE
#: ("các anh chị" would be a different register, and "các" is not an address).
_SECOND_PERSON = re.compile(rf"{_LEFT}(?:các{_H}+)?bạn{_RIGHT}", re.IGNORECASE)

#: (b) the slash form. ``chị`` is required WITH its diacritic: "anh/chi" without
#: one is a URL path or an abbreviation, never the address this corpus writes.
#: Spaces around the slash are tolerated ("anh / chị") because the corpus has
#: both.
_SLASH_FORM = re.compile(rf"{_LEFT}anh{_H}*/{_H}*chị{_RIGHT}", re.IGNORECASE)


def _phrase(phrase: str) -> re.Pattern[str]:
    """``phrase`` as a whole-word, SINGLE-LINE pattern (see :data:`_H`)."""
    return re.compile(
        _LEFT + rf"{_H}+".join(re.escape(word) for word in phrase.split()) + _RIGHT,
        re.IGNORECASE)


#: ``bạn`` inside one of these is not an address. Two vocabularies owned by
#: :mod:`kb_tone` (imported, never copied): a closed lexical compound
#: (:data:`~kb_tone.PRONOUN_EXCEPTIONS`, "bạn bè") and a third-person / noun
#: CONTEXT (:data:`~kb_tone.PRONOUN_NOT_ADDRESS`, "bạn ấy"). Matched as SPANS —
#: the lint needs a boolean, a rewriter needs positions.
_EXCEPTIONS = tuple(_phrase(word) for word in PRONOUN_EXCEPTIONS)
_NOT_ADDRESS = tuple((word, _phrase(word)) for word in PRONOUN_NOT_ADDRESS)

#: A kinship qualifier immediately after "anh/chị" ⇒ a family-relationship row,
#: not an address (:data:`kb_tone.KINSHIP_QUALIFIERS`).
_KINSHIP_AFTER = re.compile(
    rf"\A{_H}*(?:{'|'.join(re.escape(word) for word in KINSHIP_QUALIFIERS)})"
    rf"{_RIGHT}", re.IGNORECASE)

#: What a rewrite may NEVER disturb — checked by :func:`_preserved_ok` on every
#: call. Digits cover every figure, amount, duration and date in the corpus; the
#: other three are the machine-readable payloads an answer can carry.
_PRESERVED: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("digits", re.compile(r"\d+")),
    ("url", re.compile(r"https?://\S+", re.IGNORECASE)),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("marker", re.compile(r"\[c:\d+\]")),
)

#: The same payloads as SPANS, so a candidate inside one is skipped, not rewritten:
#: a URL query or an e-mail local part can carry "bạn", and reaching in corrupts it
#: — the invariant would then revert the WHOLE body, losing every other rewrite and
#: firing the ``reverted`` canary on a DATA condition. Built FROM :data:`_PRESERVED`
#: (minus bare digits), so "what must survive" and "what a rewrite may not reach
#: into" cannot drift apart.
_PAYLOAD_SPAN = re.compile(
    "|".join(pattern.pattern for name, pattern in _PRESERVED if name != "digits"),
    re.IGNORECASE)

#: Delimiter pairs whose UNCLOSED state before a candidate means "the author is
#: quoting": a quoted, back-ticked or bracketed run is a UI label, a title or a
#: citation the employee must match character for character ("Vào mục \"Yêu cầu
#: của bạn\""), so rewriting inside it turns a correct instruction into one that
#: points at nothing. Counted BEFORE the match only, so the verdict cannot change
#: when more text arrives (prefix stability) and ``[c:12]`` never flips it.
_QUOTE_PAIRS = (('"', '"'), ("`", "`"), ("“", "”"), ("[", "]"))

#: Ambiguous words, LONGEST FIRST so "chúng tôi" is reported as itself and does
#: not also report "tôi" (one defect, one line for HR).
AMBIGUOUS_PRONOUNS = ("chúng tôi", "tôi", "quý khách", "quý vị")

#: Metric labels for every vocabulary entry that can be LEFT in place — ASCII,
#: fixed, bounded (R-10: an offending word must never travel into a label value
#: unfolded). Every :data:`kb_tone.PRONOUN_NOT_ADDRESS` shape shares one label:
#: the series answers "how often did the pass refuse a 'bạn'", not which word.
_AMBIGUOUS_LABELS = {
    "chúng tôi": "chung_toi", "tôi": "toi",
    "quý khách": "quy_khach", "quý vị": "quy_vi",
    **{word: "ban_not_address" for word in PRONOUN_NOT_ADDRESS},
}

_AMBIGUOUS_RES = {phrase: _phrase(phrase) for phrase in AMBIGUOUS_PRONOUNS}

#: A sentence/line/bullet ends right before the match ⇒ the replacement may keep
#: a capital. ``:`` counts (a FAQ body is full of "Lưu ý: Bạn cần…"), and a list
#: marker counts because a bullet starts a new thought — but only when the marker
#: is the WHOLE line head, so the hyphen of "quy định-Bạn" is not read as a bullet.
_TERMINATORS = ".!?:…\n"
_LIST_MARKER = re.compile(r"(?:[-*•–—]|\d{1,3}[.)])")

#: How a replacement is cased at its position (:func:`_casing`).
_CASE_UPPER, _CASE_CAPITAL, _CASE_AS_IS = "upper", "capital", "as-is"


class AddressSpan(NamedTuple):
    """One replaced address span, in ``text`` (INPUT) coordinates."""

    start: int
    end: int
    original: str
    replacement: str


@dataclass(frozen=True)
class AddressResult:
    """Outcome of one :func:`normalize_address` call.

    ``text`` is always safe to show: either the rewritten body, or — when the
    invariant check refused the rewrite — the ORIGINAL, byte for byte. A
    partially rewritten body is never returned.
    """

    text: str
    changed: tuple[AddressSpan, ...] = ()
    skipped_ambiguous: tuple[str, ...] = ()
    reverted: bool = False

    @property
    def count(self) -> int:
        """How many address spans were replaced."""
        return len(self.changed)


# ── helpers (pure) ───────────────────────────────────────────────────────────


def _refused_spans(text: str) -> tuple[tuple[tuple[int, int], ...], tuple[str, ...]]:
    """Spans where an address word must be LEFT alone, plus the words to report.

    Three reasons, all as spans so a candidate that merely touches one is
    dropped: lexical compounds, third-person / noun contexts, payloads. Only the
    context vocabulary is NAMED — a lexical compound is not a judgement call,
    while "bạn ấy" may well be a sentence HR wants to reword.
    """
    spans = [match.span()
             for pattern in _EXCEPTIONS for match in pattern.finditer(text)]
    named: list[str] = []
    for word, pattern in _NOT_ADDRESS:
        hits = [match.span() for match in pattern.finditer(text)]
        if hits:
            spans.extend(hits)
            named.append(word)
    spans.extend(match.span() for match in _PAYLOAD_SPAN.finditer(text))
    return tuple(spans), tuple(named)


def _inside_quote(head: str) -> bool:
    """Is the author QUOTING at the end of ``head``? (see :data:`_QUOTE_PAIRS`)"""
    return any(head.count(opener) % 2 if opener == closer
               else head.count(opener) > head.count(closer)
               for opener, closer in _QUOTE_PAIRS)


def _in_slash_chain(text: str, start: int, end: int) -> bool:
    """Is this "anh/chị" part of a longer slash list? ⇒ kinship, not an address.

    Guarded on BOTH sides: "Anh/Chị/Em ruột" by the trailing slash (the form the
    census found), "Cha/Mẹ/Anh/Chị" by the leading one — stricter than R-9 asks,
    in the safe direction (a missed rewrite is a tone miss, a wrong one corrupts
    a policy checklist).
    """
    return (text[:start].rstrip().endswith("/")
            or re.match(rf"\A{_H}*/", text[end:]) is not None)


def _dangling(text: str, end: int) -> bool:
    """Is the match the last thing on its line, with another line to come?

    "Chế độ cho bạn\\nbè đồng nghiệp" must not become "anh chị\\nbè": the compound
    proving this "bạn" is not an address sits on the NEXT line, where a
    single-line window (:data:`_H`) cannot see it. Leaving it is both the safe and
    the prefix-stable reading (a cut lands right after a newline, so a prefix sees
    the same empty tail). A body that simply ENDS with "bạn" is still rewritten.
    """
    line_tail, newline, _rest = text[end:].partition("\n")
    return bool(newline) and not line_tail.strip()


def _candidates(text: str) -> tuple[tuple[tuple[int, int], ...], tuple[str, ...]]:
    """Address spans to replace (left to right, non-overlapping) + words refused."""
    skip, named = _refused_spans(text)

    def blocked(start: int, end: int) -> bool:
        return (any(start < skip_end and skip_start < end
                    for skip_start, skip_end in skip)
                or _inside_quote(text[:start])
                or _dangling(text, end))

    found = [match.span() for match in _SECOND_PERSON.finditer(text)
             if not blocked(*match.span())]
    found += [match.span() for match in _SLASH_FORM.finditer(text)
              if not blocked(*match.span())
              and not _in_slash_chain(text, *match.span())
              and not _KINSHIP_AFTER.match(text[match.end():])]
    return tuple(sorted(found)), named


def _starts_a_sentence(text: str, start: int) -> bool:
    """Does a sentence / line / bullet begin at ``start``? (text BEFORE it only)"""
    head = text[:start].rstrip()
    if not head:
        return True                       # start of the body
    if head[-1] in _TERMINATORS:
        return True
    return bool(_LIST_MARKER.fullmatch(head[head.rfind("\n") + 1:].lstrip()))


def _shouting(text: str, start: int, end: int) -> bool:
    """Is the candidate inside an ALL-CAPS heading ("LƯU Ý: BẠN PHẢI NỘP…")?

    Judged on the line head UP TO the match only (never the rest of the line), so
    the verdict depends on text already streamed — the same prefix-stability rule
    every other decision here obeys. An all-caps head implies the match itself is
    all-caps, so no separate check is needed.
    """
    head = text[text.rfind("\n", 0, start) + 1:end]
    return head == head.upper() and any(char.isalpha() for char in head)


def _casing(text: str, start: int, end: int) -> str:
    """Positional casing verdict for the span (only text BEFORE its end is read)."""
    if _shouting(text, start, end):
        return _CASE_UPPER
    return _CASE_CAPITAL if _starts_a_sentence(text, start) else _CASE_AS_IS


def _replacement(address: str, original: str, casing: str) -> str:
    """The address to write in place of ``original``.

    Capitalised only where BOTH hold: the span opens a sentence AND the source
    capitalised it. So "Bạn cần…" → "Anh chị cần…", while a mid-sentence "nhờ
    Anh/Chị lưu ý" → "nhờ anh chị lưu ý" — uniform, because capitalising an
    address mid-sentence is the officialese habit R-9 flattens. A lower-case
    source at a sentence start stays lower-case: this pass fixes the address, not
    the typography. An ALL-CAPS heading keeps shouting ("BẠN" → "ANH CHỊ").
    """
    base = address.strip() or persona.ADDRESS
    if casing == _CASE_UPPER:
        return base.upper()
    if casing == _CASE_CAPITAL and original[:1].isupper():
        return base[:1].upper() + base[1:]
    return base


def _without(text: str, spans: tuple[tuple[int, int], ...]) -> str:
    """``text`` with ``spans`` cut out — the "everything else" of a rewrite."""
    out: list[str] = []
    cursor = 0
    for start, end in spans:
        out.append(text[cursor:start])
        cursor = end
    out.append(text[cursor:])
    return "".join(out)


def _preserved_ok(source: str, result: str) -> str:
    """``""`` when every preserved payload survived, else the class that moved."""
    for name, pattern in _PRESERVED:
        if Multiset(pattern.findall(source)) != Multiset(pattern.findall(result)):
            return name
    return ""


def _invariant_ok(
    source: str, result: str,
    in_spans: tuple[tuple[int, int], ...], out_spans: tuple[tuple[int, int], ...],
) -> str:
    """``""`` when the rewrite provably changed nothing but the address spans.

    Two independent checks, because "only the address changed" is the whole
    licence this module has to touch a reviewed answer:

    (i) **context identity** — cut the replaced spans out of the input and the
        replacement spans out of the output; the two must be identical. Output
        and span bookkeeping are derived separately, so a dropped character, a
        mis-ordered span or ANY edit outside an address span (including a
        reordered figure, which a multiset cannot see) is caught here.
    (ii) **payload identity** — multisets of digit runs, URLs, e-mails and
        ``[c:id]`` markers must match. This guards what goes INSIDE a
        replacement, where leg (i) is blind by construction: an address word can
        never legitimately carry a figure, a link or a marker.
    """
    if _without(source, in_spans) != _without(result, out_spans):
        return "context"
    moved = _preserved_ok(source, result)
    return f"payload:{moved}" if moved else ""


def _ambiguous_in(text: str) -> tuple[str, ...]:
    """Ambiguous words present in ``text``, longest form first, each once."""
    masked = text
    found: list[str] = []
    for phrase in AMBIGUOUS_PRONOUNS:
        pattern = _AMBIGUOUS_RES[phrase]
        if pattern.search(masked):
            found.append(phrase)
            masked = pattern.sub(" ", masked)
    return tuple(found)


def _record(outcome: str, ambiguous: tuple[str, ...]) -> None:
    """Count one pass. Observability only — never changes the returned text."""
    ADDRESS_PASS.labels(outcome=outcome).inc()
    for phrase in ambiguous:
        ADDRESS_AMBIGUOUS.labels(pronoun=_AMBIGUOUS_LABELS[phrase]).inc()


# ── public API ───────────────────────────────────────────────────────────────


def normalize_address(text: str, *, address: str = persona.ADDRESS) -> AddressResult:
    """Rewrite ONLY the reader-address words of ``text`` to ``address`` (R-9).

    Pure, deterministic and idempotent; see the module docstring for the two
    rules, the words deliberately left alone, and the prefix-stability property
    the streaming composer depends on.

    ``address`` exists for OQ-2 (addressing by known gender later — "anh" /
    "chị") and defaults to :data:`kb_persona.ADDRESS`. There is NO gender
    detection, flag or setting here: a caller that knows passes the word.

    Fails loud by reverting: if :func:`_invariant_ok` cannot prove the rewrite
    touched nothing but address spans, the ORIGINAL text comes back with
    ``reverted=True``, a WARNING is logged and ``outcome="reverted"`` counted. A
    body that might have lost a figure is never shown — a stiff voice is the
    cheaper defect by far.
    """
    source = text or ""
    spans, refused = _candidates(source)
    ambiguous = _ambiguous_in(source) + refused
    if not spans:
        _record(OUTCOME_UNCHANGED, ambiguous)
        return AddressResult(text=source, skipped_ambiguous=ambiguous)

    parts: list[str] = []
    changed: list[AddressSpan] = []
    out_spans: list[tuple[int, int]] = []
    cursor = 0
    length = 0
    for start, end in spans:
        original = source[start:end]
        written = _replacement(address, original, _casing(source, start, end))
        lead = source[cursor:start]
        parts.append(lead)
        length += len(lead)
        out_spans.append((length, length + len(written)))
        parts.append(written)
        length += len(written)
        changed.append(AddressSpan(start, end, original, written))
        cursor = end
    parts.append(source[cursor:])
    result = "".join(parts)

    broken = _invariant_ok(source, result, spans, tuple(out_spans))
    if broken:
        logger.warning(
            "kb address pass REVERTED (%s): a rewrite would have changed more than "
            "the %d address span(s) — serving the original body", broken, len(spans))
        _record(OUTCOME_REVERTED, ambiguous)
        return AddressResult(text=source, skipped_ambiguous=ambiguous, reverted=True)
    _record(OUTCOME_REWRITTEN, ambiguous)
    return AddressResult(
        text=result, changed=tuple(changed), skipped_ambiguous=ambiguous)


def normalized(text: str, *, address: str = persona.ADDRESS) -> str:
    """:func:`normalize_address` when only the text is wanted (the wiring sites)."""
    return normalize_address(text, address=address).text


__all__ = [
    "ADDRESS_AMBIGUOUS", "ADDRESS_PASS", "AMBIGUOUS_PRONOUNS", "AddressResult",
    "AddressSpan", "OUTCOME_REVERTED", "OUTCOME_REWRITTEN", "OUTCOME_UNCHANGED",
    "normalize_address", "normalized",
]
