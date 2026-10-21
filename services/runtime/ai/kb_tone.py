"""Deterministic tone lint for the "Tím" persona (R-32; Harness **Validation**).

A persona that is only described in a prompt is a wish, not a guarantee
(rules.md §0). This module turns the voice brief in
:mod:`services.runtime.ai.kb_persona` into **decidable rules**: no model call, no
randomness, same verdict on every machine and every replay.

Public API — PINNED, the golden-set runner (R-33 / T-26) imports exactly this::

    lint(text: str) -> list[str]     # issue codes, stable strings, sorted
    score(text: str) -> float        # 0.0 … 1.0, 1.0 = clean

Issue codes are ``kind`` or ``kind:detail``; :func:`issue_kind` returns the kind,
which is the only thing that ever becomes a metric label (bounded cardinality,
R-10 — a banned phrase or a slang word must never travel into a label value).

Two severities:

* **hard** (:data:`HARD_KINDS`) — wrong self-reference, robotic officialese, rude
  slang, an English-only reply. These say the voice is simply wrong.
* **soft** — long sentences, emoji count/choice. Style drift, not a defect.

What this module is NOT: a correctness check. Facts are guarded by the
deterministic verifier (:mod:`kb_answer_verify`), which the persona does not
touch. A tone violation on a composed answer is therefore observed
(:func:`post_check`) and never allowed to withhold an answer the verifier already
proved — a correct answer in a slightly stiff voice still helps the employee.
:func:`post_check` does split the reply in two, though
(:func:`split_frame`): the persona's own FRAME lines are curated copy, so a hard
issue there is a code defect and gets its own canary counter, while the body
stays observe-only.
"""
from __future__ import annotations

import logging
import re
import unicodedata

from prometheus_client import Counter

from . import kb_persona as persona
from .kb_scope import fold

logger = logging.getLogger("agentos.runtime.ai.kb_tone")

#: Tone violations seen on COMPOSED (T2) answers and, since kb-golden-90 R-2, on FAQ
#: answers at publish time (``faq_clean.observe_tone``) — observe-only, by issue kind.
#: Bounded labels: the kind is one of a fixed vocabulary, never the offending text.
TONE_VIOLATIONS = Counter(
    "agentos_kb_tone_violations_total",
    "Persona tone-lint violations found on a composed KB answer, by issue kind",
    ["kind"],
)

#: Tone violations found in the persona's OWN frame lines (openers/closers) of a
#: served reply. A separate series because it means something different: the
#: frame pool is curated copy that ``test_kb_persona`` lints line by line, so a
#: non-zero value here is a CODE defect (copy shipped unlinted), not model drift.
#: Expected to stay flat at zero — it is a canary, not a workload metric.
TONE_FRAME_VIOLATIONS = Counter(
    "agentos_kb_tone_frame_violations_total",
    "Persona tone-lint violations found in curated FRAME copy (should stay 0)",
    ["kind"],
)

# ── rule data ────────────────────────────────────────────────────────────────

#: Officialese that makes the assistant read like a circular instead of a
#: colleague. Folded + diacritic-free so a mis-typed variant still matches.
BANNED_PHRASES = (
    "theo quy dinh hien hanh",
    "kinh gui",
    "quy anh/chi",
    "quy anh chi",
    "xin thong bao",
    "can cu vao",
    "tran trong",
    "nay thong bao",
)

#: Self-references / addresses the persona must never use (OQ-1). ``tôi``/``bạn``
#: break the "Tím/em ↔ anh chị" rule; ``quý khách``/``quý vị`` treat a colleague
#: like a customer. ``em`` is now ALLOWED (the cute self-reference). Matched WITH
#: diacritics (on lower-cased text): folding would collide "bạn" with the common
#: "ban" (ban giám đốc, ban hành) and "tôi" with "tới".
BANNED_PRONOUNS = ("tôi", "bạn", "quý khách", "quý vị")

#: ``bạn`` inside these compounds is NOT an address — skipping them keeps the rule
#: usable on answers that quote policy text ("bạn đời" = spouse in benefit rules,
#: "bạn bè đồng nghiệp", "bạn đọc").
PRONOUN_EXCEPTIONS = (
    "bạn bè", "bạn đời", "bạn đọc", "bạn hàng", "bạn thân", "người bạn",
    "bạn đồng hành",
)

#: "bạn" here is a NOUN or a THIRD person, not the reader: a demonstrative
#: ("bạn ấy đã nộp"), an attributive ("bạn nữ đang mang thai"), an apposition with
#: a role noun ("một bạn nhân viên", "các bạn sinh viên") or a counting
#: classifier. Rewriting the address word in those shapes changes WHO the sentence
#: is about — the one thing R-9 may never do — so :mod:`kb_address` leaves them
#: in place and counts them (``ban_not_address``) instead of guessing.
#:
#: Bounded on purpose: the register HR writes in, not a dictionary. A shape that
#: is not listed is simply handled by the rules around it; an entry whose OTHER
#: reading is second person ("bạn học liên thông" = you study) is listed anyway,
#: because a missed rewrite is a tone miss while a wrong one changes meaning.
#: Separate from :data:`PRONOUN_EXCEPTIONS` (a closed lexical compound, which the
#: lint masks) because this list is a CONTEXT read: the lint keeps flagging
#: ``wrong_pronoun:bạn`` on these, which is how a sentence that needs a human
#: reword stays visible instead of being papered over.
PRONOUN_NOT_ADDRESS = (
    "bạn ấy", "bạn đó", "bạn này", "bạn kia", "bạn nọ",
    "bạn nam", "bạn nữ", "bạn trẻ", "bạn gái", "bạn trai",
    "bạn học", "bạn cùng", "bạn đồng nghiệp",
    "bạn nhân viên", "bạn sinh viên", "bạn thực tập",
    "một bạn", "hai bạn", "ba bạn", "mấy bạn", "vài bạn",
)

#: A kinship qualifier right after "anh/chị" makes the slash an ALTERNATION in a
#: family-relationship checklist ("Anh/Chị ruột: giấy khai sinh") rather than the
#: way the reader is addressed — the same trap as the "Anh/Chị/Em ruột" chain, one
#: word shorter, so :mod:`kb_address` leaves it exactly as written.
KINSHIP_QUALIFIERS = (
    "ruột", "họ", "cả", "kế", "nuôi", "dâu", "rể", "chồng", "vợ",
)

#: Rude register — never acceptable, however friendly the rest of the reply is.
#: Kept deliberately short: a guardrail list, not a profanity dictionary. Matched
#: WITH diacritics for the same reason as the pronouns ("vãi" ≠ "vai trò",
#: "đéo" ≠ "dẻo", "éo" ≠ "kéo").
RUDE_SLANG = ("vãi", "vcl", "vkl", "vl", "cmnr", "cmn", "đmm", "đm", "đéo", "éo")

#: A sentence longer than this reads like a clause of a decree.
MAX_SENTENCE_WORDS = 24

#: More than this many emoji stops being "light" (R-32 "emoji vừa phải").
MAX_EMOJI = 3

#: Below this many words an English-looking fragment is not evidence of an
#: English reply (a product name, a code, an acronym).
MIN_WORDS_FOR_LANGUAGE = 5

#: Distinct English function words needed before a reply is called English-only.
MIN_EN_HINTS = 2

_EN_HINTS = frozenset({
    "the", "and", "you", "your", "is", "are", "was", "were", "please", "we",
    "can", "this", "that", "for", "with", "of", "to", "will", "should", "there",
})

#: Vietnamese-specific letters. Their ABSENCE is what makes "this may not be
#: Vietnamese" checkable without a language model.
_VI_LETTERS = re.compile(
    "[ăâđêôơưĂÂĐÊÔƠƯàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩị"
    "òóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ"
    "ÀÁẢÃẠẰẮẲẴẶẦẤẨẪẬÈÉẺẼẸỀẾỂỄỆÌÍỈĨỊ"
    "ÒÓỎÕỌỒỐỔỖỘỜỚỞỠỢÙÚỦŨỤỪỨỬỮỰỲÝỶỸỴ]"
)

#: Pictographic ranges, wide enough for the whole emoji keyboard. Variation
#: selectors, ZWJ and skin-tone modifiers are excluded so they are not counted as
#: separate emoji; a multi-codepoint cluster still counts once per base glyph,
#: which errs toward flagging — the safe direction for a cap.
_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\U0001F1E6-\U0001F1FF]"
)

#: Sentence boundaries. Emoji end a thought in this voice, so they split too —
#: otherwise "… chắc chắn 🥲 Tím dừng ở đây." would read as one long sentence.
_SENTENCE_SPLIT = re.compile(
    "[.!?…;\n]|[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF]"
)

#: A span between double quotation marks — straight ``"…"`` or curly ``“…”``. Text
#: in there is a QUOTATION the reply is pointing at (a UI label "Yêu cầu của tôi",
#: a line of policy text), not the voice the assistant speaks in, so the pronoun
#: rules must not read an address out of it (OQ-22, B 2026-10-20). DOUBLE marks
#: only: an apostrophe is ordinary punctuation in this register, and treating it as
#: an opening quote would blank half a sentence. An unpaired mark matches nothing,
#: so a reply that merely opens a quote is still linted in full.
_QUOTED = re.compile("\"[^\"]*\"|\u201c[^\u201d]*\u201d")

_WORD = re.compile(r"[0-9A-Za-z\u00C0-\u1EF9]")

#: Word characters for Vietnamese-aware WHOLE-WORD matching, as a regex class
#: BODY (no brackets) so it composes into a lookaround. Shared with
#: :mod:`kb_address`, which needs the same boundaries positionally — one class,
#: so the lint and the rewriter can never disagree about where a word ends.
WORD_CHARS = "0-9A-Za-z\u00C0-\u1EF9"

# ── issue kinds ──────────────────────────────────────────────────────────────

KIND_BANNED_PHRASE = "banned_phrase"
KIND_WRONG_PRONOUN = "wrong_pronoun"
KIND_RUDE_SLANG = "rude_slang"
KIND_ENGLISH_ONLY = "english_only"
KIND_LONG_SENTENCE = "long_sentence"
KIND_TOO_MANY_EMOJI = "too_many_emoji"
KIND_EMOJI_NOT_ALLOWED = "emoji_not_allowed"

#: Issues that mean the voice is WRONG (not merely drifting).
HARD_KINDS = frozenset({
    KIND_BANNED_PHRASE, KIND_WRONG_PRONOUN, KIND_RUDE_SLANG, KIND_ENGLISH_ONLY,
})

#: Penalty per issue, used by :func:`score`. Hard issues cost half the score, so
#: two of them floor it — a reply with two wrong pronouns is not "half right".
PENALTIES = {
    KIND_BANNED_PHRASE: 0.5,
    KIND_WRONG_PRONOUN: 0.5,
    KIND_RUDE_SLANG: 0.5,
    KIND_ENGLISH_ONLY: 0.5,
    KIND_LONG_SENTENCE: 0.15,
    KIND_TOO_MANY_EMOJI: 0.2,
    KIND_EMOJI_NOT_ALLOWED: 0.1,
}


def issue_kind(issue: str) -> str:
    """The bounded kind of an issue code — ``"wrong_pronoun:toi"`` → ``"wrong_pronoun"``."""
    return (issue or "").split(":", 1)[0]


def is_hard(issue: str) -> bool:
    """True when ``issue`` means the voice is wrong, not just stiff."""
    return issue_kind(issue) in HARD_KINDS


# ── helpers ──────────────────────────────────────────────────────────────────


def _plain(text: str) -> str:
    """Lower-cased, NFC-normalised, whitespace-collapsed — diacritics KEPT.

    The matching surface for pronouns and slang, where a diacritic is the only
    thing separating a banned word from an ordinary one. The diacritic-FREE
    surface (used for officialese, where a mis-typed accent should still match)
    is :func:`services.runtime.ai.kb_scope.fold` — reused, not re-implemented.
    """
    return " ".join(unicodedata.normalize("NFC", (text or "").lower()).split())


def _words(fragment: str) -> list[str]:
    """Word-ish tokens of ``fragment`` (punctuation-only tokens dropped)."""
    return [token for token in (fragment or "").split() if _WORD.search(token)]


def _spans(needle: str, haystack: str) -> list[tuple[int, int]]:
    """Every whole-word span of ``needle`` in ``haystack``.

    The boundary class covers Vietnamese letters too, so a short needle only
    matches as a whole word — "éo" does not match inside "kéo", and "bạn" is
    caught on its own but not inside a single longer token.
    """
    pattern = rf"(?<![{WORD_CHARS}]){re.escape(needle)}(?![{WORD_CHARS}])"
    return [match.span() for match in re.finditer(pattern, haystack)]


def _standalone(needle: str, haystack: str) -> bool:
    """``needle`` present in ``haystack`` as a whole word."""
    return bool(_spans(needle, haystack))


def emoji_in(text: str) -> list[str]:
    """Every pictographic character in ``text``, in order of appearance."""
    return _EMOJI.findall(text or "")


def sentences(text: str) -> list[str]:
    """Sentence-ish fragments, bullet markers removed, empties dropped."""
    out: list[str] = []
    for raw in _SENTENCE_SPLIT.split(text or ""):
        fragment = raw.strip().lstrip("•-–—*").strip()
        if fragment:
            out.append(fragment)
    return out


def _masked(plain: str) -> str:
    """``plain`` with the closed lexical compounds and quoted spans blanked out.

    :data:`PRONOUN_EXCEPTIONS` are not addresses at all ("bạn đời" = spouse), so
    the lint must not see them. A :data:`_QUOTED` span is not the assistant's own
    voice either (OQ-22) — it is blanked length-for-length so a span taken from the
    result still lines up with this same string. Offsets inside the returned string
    are only ever compared with other offsets taken from the SAME string.

    One rule for every banned word, not an exception for one label: whatever is
    quoted is quoted. The cost is stated, not hidden — a genuine self-reference
    written inside quotation marks escapes the lint (B accepted that trade, the
    publish-time FAQ lint is what catches wrong voice in source content).
    """
    for phrase in PRONOUN_EXCEPTIONS:
        plain = plain.replace(phrase, " ")
    return _QUOTED.sub(lambda match: " " * len(match.group()), plain)


def _pronoun_issues(plain: str) -> list[str]:
    """Banned self-references in ``plain`` (lower-cased, diacritics kept)."""
    masked = _masked(plain)
    return [
        f"{KIND_WRONG_PRONOUN}:{pronoun}"
        for pronoun in BANNED_PRONOUNS
        if _standalone(pronoun, masked)
    ]


def pronoun_of(issue: str) -> str:
    """The banned word a ``wrong_pronoun:…`` code names (``""`` for any other kind)."""
    kind, _, detail = (issue or "").partition(":")
    return detail if kind == KIND_WRONG_PRONOUN else ""


def is_third_person(issue: str, text: str) -> bool:
    """Is EVERY occurrence of ``issue``'s pronoun in ``text`` a third-person read?

    A ``wrong_pronoun`` finding is only a *voice* defect when the word addresses
    the reader. :data:`PRONOUN_NOT_ADDRESS` already enumerates the shapes where it
    does not ("bạn ấy đã nộp", "các bạn sinh viên") — this reads that ONE
    vocabulary rather than listing cases, so a shape added there is classified
    here with no further edit, and a pronoun with no such shape (``tôi``,
    ``quý khách``) can never be excused.

    "Every", not "any", on purpose: a reply that says both "bạn ấy đã nộp" AND
    "bạn cần nộp" is still addressing the reader wrongly, so it stays hard.
    ``False`` when the pronoun is not actually in ``text`` — an unverifiable claim
    is never an excuse (``.kiro/steering/rules.md`` §0 invariant 4).
    """
    pronoun = pronoun_of(issue)
    if not pronoun:
        return False
    masked = _masked(_plain(text))
    hits = _spans(pronoun, masked)
    if not hits:
        return False
    covered = [span for shape in PRONOUN_NOT_ADDRESS
               if pronoun in shape for span in _spans(shape, masked)]
    return all(any(start >= low and end <= high for low, high in covered)
               for start, end in hits)


def third_person_issues(text: str) -> list[str]:
    """The subset of :func:`lint` findings that are third-person reads, not voice.

    What the golden dialog gate reports separately from the hard count (OQ-7):
    gating on these would block a release over a sentence ABOUT somebody, which
    :mod:`kb_address` deliberately refuses to rewrite (TD-0507).
    """
    return [issue for issue in lint(text) if is_third_person(issue, text)]


def _language_issues(text: str, folded: str) -> list[str]:
    """``english_only`` when the reply is long enough to judge and reads English."""
    tokens = _words(folded)
    if len(tokens) < MIN_WORDS_FOR_LANGUAGE or _VI_LETTERS.search(text or ""):
        return []
    hits = {token.strip(".,;:!?()[]\"'") for token in tokens} & _EN_HINTS
    return [KIND_ENGLISH_ONLY] if len(hits) >= MIN_EN_HINTS else []


def _emoji_issues(text: str) -> list[str]:
    """Emoji budget + the allowed set (:data:`kb_persona.ALLOWED_EMOJI`)."""
    found = emoji_in(text)
    issues: list[str] = []
    if len(found) > MAX_EMOJI:
        issues.append(f"{KIND_TOO_MANY_EMOJI}:{len(found)}")
    for char in dict.fromkeys(found):
        if char not in persona.ALLOWED_EMOJI:
            issues.append(f"{KIND_EMOJI_NOT_ALLOWED}:{char}")
    return issues


# ── public API (pinned — the golden runner imports these) ────────────────────


def lint(text: str) -> list[str]:
    """Tone issues in ``text``, as sorted stable issue codes (``[]`` = clean).

    Pure and deterministic: no I/O, no model, no clock. An empty string is clean
    — "said nothing" is a different defect, caught by the cascade's verdicts.
    """
    body = (text or "").strip()
    if not body:
        return []
    folded = fold(body)
    plain = _plain(body)
    issues: list[str] = []
    for phrase in BANNED_PHRASES:
        if phrase in folded:
            issues.append(f"{KIND_BANNED_PHRASE}:{phrase}")
    issues.extend(_pronoun_issues(plain))
    for word in RUDE_SLANG:
        if _standalone(word, plain):
            issues.append(f"{KIND_RUDE_SLANG}:{word}")
    issues.extend(_language_issues(body, folded))
    for fragment in sentences(body):
        count = len(_words(fragment))
        if count > MAX_SENTENCE_WORDS:
            issues.append(f"{KIND_LONG_SENTENCE}:{count}")
    issues.extend(_emoji_issues(body))
    return sorted(set(issues))


def score(text: str) -> float:
    """Voice conformance of ``text`` in ``[0.0, 1.0]`` (1.0 = no issue found).

    A weighted deduction (:data:`PENALTIES`) rather than a pass/fail, so the
    golden report (R-33) can show "the voice slipped a bit" separately from "the
    voice is wrong". Rounded to 3 decimals so two runs compare exactly.
    """
    total = sum(PENALTIES.get(issue_kind(issue), 0.1) for issue in lint(text))
    return round(max(0.0, min(1.0, 1.0 - total)), 3)


def split_frame(text: str) -> tuple[tuple[str, ...], str]:
    """Split a FINAL reply into ``(persona frame lines, the body)``.

    The frame lines are the closed-set openers/closers
    (:data:`kb_persona.PERSONA_FRAME_LINES`), matched as whole stripped lines —
    the same normalisation the output verifier uses for its citation carve-out, so
    the two can never disagree about what counts as frame.

    Why the split matters: the two halves have different owners. The frame is
    OURS (curated copy, so a hard tone issue there is a code defect that must be
    impossible), the body is the grounded answer the verifier already proved (so
    tone there is observed, never withheld).
    """
    frame: list[str] = []
    body: list[str] = []
    for line in (text or "").splitlines():
        (frame if line.strip() in persona.PERSONA_FRAME_LINES else body).append(line)
    return tuple(frame), "\n".join(body)


def frame_issues(text: str) -> list[str]:
    """Hard tone issues in the persona-OWNED frame lines of ``text``.

    Always ``[]`` in a healthy build: every pool line is linted by the persona
    test suite, so this is a runtime canary for "someone added copy without
    linting it", not a filter.
    """
    frame, _body = split_frame(text)
    return sorted({
        issue for line in frame for issue in lint(line) if is_hard(issue)
    })


def post_check(text: str, *, turn_id: str = "") -> list[str]:
    """Observe tone on a COMPOSED answer. Never blocks — log + metric only.

    Called after the deterministic verifier has already accepted the answer, so
    the content is proven; withholding it over wording would cost the employee a
    correct answer. Hard issues are counted so a prompt regression shows up in
    ``agentos_kb_tone_violations_total`` instead of in a support ticket.

    The reply is judged in its two halves (:func:`split_frame`):

    * **frame** — persona-owned curated copy. A hard issue here is impossible by
      construction (the whole pool is linted by ``test_kb_persona``), so it is
      counted on its own canary series
      (``agentos_kb_tone_frame_violations_total``) and logged at ERROR: it means
      copy reached production without passing the lint.
    * **body** — the grounded answer. Observe-only, as before: the count is
      exposed, the answer still ships. Cleaning a stiff FAQ body is a
      PUBLISH-time job (it must stay a verbatim substring of its source), not
      something to do behind the verifier's back at serve time.

    Returns the hard issues of both halves (sorted) — identical to the previous
    behaviour for any reply whose frame is clean, which is every healthy reply.
    """
    frame = frame_issues(text)
    for issue in frame:
        TONE_FRAME_VIOLATIONS.labels(kind=issue_kind(issue)).inc()
    if frame:
        logger.error("kb turn %s: persona FRAME copy failed its own tone lint %s "
                     "— curated copy must never reach a reply unlinted",
                     turn_id or "?", ",".join(frame))
    _frame_lines, body = split_frame(text)
    issues = [issue for issue in lint(body) if is_hard(issue)]
    for issue in issues:
        TONE_VIOLATIONS.labels(kind=issue_kind(issue)).inc()
    if issues:
        logger.warning("kb turn %s: persona tone violation(s) %s",
                       turn_id or "?", ",".join(issues))
    return sorted(set(frame) | set(issues))


__all__ = [
    "BANNED_PHRASES", "BANNED_PRONOUNS", "HARD_KINDS", "KIND_BANNED_PHRASE",
    "KIND_EMOJI_NOT_ALLOWED", "KIND_ENGLISH_ONLY", "KIND_LONG_SENTENCE",
    "KIND_RUDE_SLANG", "KIND_TOO_MANY_EMOJI", "KIND_WRONG_PRONOUN",
    "KINSHIP_QUALIFIERS",
    "MAX_EMOJI", "MAX_SENTENCE_WORDS", "PENALTIES", "PRONOUN_EXCEPTIONS",
    "PRONOUN_NOT_ADDRESS",
    "RUDE_SLANG", "TONE_FRAME_VIOLATIONS", "TONE_VIOLATIONS", "WORD_CHARS",
    "emoji_in",
    "frame_issues", "is_hard", "is_third_person", "issue_kind",
    "lint", "post_check", "pronoun_of", "score", "sentences", "split_frame",
    "third_person_issues",
]
