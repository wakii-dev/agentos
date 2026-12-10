"""Deterministic TEXT rules behind the R-31 ask-back (spec kb-clarify-intent-first).

Split out of :mod:`services.runtime.ai.kb_clarify` on 2026-10-15 for the 500-LOC
guardrail (rules.md §6.2) — exactly like :mod:`kb_persona_copy` before it. It is
an internal split, **NOT a second surface**: :mod:`kb_clarify` re-exports every
public name, so callers keep importing ``kb_clarify.*`` and there is still ONE
place that decides when the assistant may ask back.

What lives here: the pure string rules, none of which touches a hit, a score or an
option — "what is a word" (:func:`words`), "what is this question ABOUT"
(:func:`topic_terms`, :func:`topic_phrase`), "is this candidate on that topic"
(:func:`covers_topic`), "is this heading a spreadsheet row" (:func:`is_row`), and
"what distinguishes this case from the others" (:func:`distinguishing_label`).
What stays in :mod:`kb_clarify`: grouping the hits, the five original conditions,
the escape option and the ask-back budget.

Everything is folded through :func:`services.runtime.ai.kb_scope.fold` (reused,
never re-implemented) so diacritics and casing never decide anything.
"""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Collection, Iterable, Sequence

from services.runtime.knowledge import sheet_markdown

from . import kb_scope as scope_mod
from .redactor import Redactor

#: Folded Vietnamese document-structure words + generic filler. Carrying no case
#: information, they must never make two headings look "different".
STRUCTURE = frozenset({
    "dieu", "chuong", "khoan", "muc", "phan", "phu", "luc", "tiet", "diem",
    "bang", "bieu", "mau", "so", "thu", "tu", "quy", "dinh", "quyet", "trinh",
    "van", "ban", "noi", "dung", "chung", "khac", "va", "hoac", "cua", "cho",
    "ve", "theo", "tai", "trong", "voi", "la", "cac", "nhung", "tren", "duoi",
})

#: The SAME structure words with their diacritics, used ONLY to build a button
#: label (R-3). Folding collapses distinct Vietnamese words — "thử" (thử việc,
#: probation) and "thứ" (ordinal) both fold to "thu" — so stripping by the folded
#: form cut "Nghỉ phép thử việc" down to "việc". Detection keeps comparing folded
#: tokens (accent-insensitive matching is right there); the label keeps every word
#: the user would recognise as the case.
STRUCTURE_LABEL = frozenset({
    "điều", "chương", "khoản", "mục", "phần", "phụ", "lục", "tiết", "điểm",
    "bảng", "biểu", "mẫu", "số", "thứ", "từ", "quy", "định", "quyết", "trình",
    "văn", "bản", "nội", "dung", "chung", "khác", "và", "hoặc", "của", "cho",
    "về", "theo", "tại", "trong", "với", "là", "các", "những", "trên", "dưới",
})

#: Question words + grammatical glue + address/politeness (WITH their marks), dropped
#: before a question's TOPIC words are read (R-1). A CLOSED, hand-curated list, NOT a
#: general stoplist: everything domain-bearing must survive, so "phép", "nghỉ",
#: "lương", "phụ", "quy", "định" are deliberately absent (they ARE the topic) even
#: though :data:`STRUCTURE` drops some of them when comparing two HEADINGS.
#:
#: Seeded from the retrieval leg's own interrogative list
#: (``knowledge/lexical_leg.py :: _VI_STOPWORDS_RAW``, kept as a copy rather than
#: an import so the two can be tuned for their different jobs — that list is the
#: denominator of a search threshold, this one decides what a question is ABOUT)
#: plus the pronouns/particles of ``kb_answer_router._FAQ_STOP``.
TOPIC_STOP_WORDS: tuple[str, ...] = (
    # interrogatives / quantity questions
    "được", "mấy", "bao", "nhiêu", "nào", "gì", "sao", "thế", "thể", "đâu", "khi",
    "lâu", "ra", "vào",
    # grammatical glue. "tại" is absent on purpose: it folds onto "tài"
    # ("tài khoản", "tài liệu", "tài sản"), which IS a topic, and a stray
    # preposition only ever makes the coverage bar stricter — the safe direction.
    "là", "có", "không", "thì", "và", "của", "cho", "các", "những", "một",
    "như", "phải", "về", "với", "trong", "nếu", "để", "theo", "trên",
    "dưới", "hay", "hoặc", "cũng", "rồi", "mà", "nữa", "đây", "đấy", "gồm",
    # address / politeness / self-reference
    "anh", "chị", "em", "mình", "tôi", "bạn", "hỏi", "muốn", "biết",
    "xin", "nhé", "nha", "vậy", "giúp", "dùm", "ak", "ơi", "nhỉ",
)
#: The folded form every comparison above uses. DERIVED from
#: :data:`TOPIC_STOP_WORDS` (one source), so the typed-with-marks list used by
#: :func:`topic_phrase` cannot drift from the folded list retrieval-side rules use.
TOPIC_STOP = frozenset(scope_mod.fold(word) for word in TOPIC_STOP_WORDS)
#: The same words AS TYPED (NFC, lower-cased) — see :func:`_is_stop_word`.
_TOPIC_STOP_MARKED = frozenset(TOPIC_STOP_WORDS)

#: Below this a token is noise once diacritics are gone ("ca", "ke", …).
MIN_TOKEN = 3

#: A question with at most this many topic words must be covered ENTIRELY by a
#: candidate section; a longer one only has to reach :data:`TOPIC_MIN_RATIO`.
#: Rationale: with 2-3 topic words every one of them IS the subject ("nghỉ phép
#: năm"), while a long question carries incidental words no single section repeats.
#: Also read by :func:`kb_conversation_state.follow_up` (#2861): a topic this short
#: is the size of an elided follow-up, so on a settled thread it is never gated.
TOPIC_SHORT_TERMS = 3

#: Share of a long question's topic words a candidate must contain. 2/3 measured
#: on the 2026-10-15 CI incident: the four false "cases" of "Nghỉ phép năm được
#: mấy ngày?" (topic words nghi · phep · nam · ngay ⇒ bar 3 of 4) cover at most
#: 3 — and the only one that reaches 3 is a spreadsheet row, which R-2 drops — so
#: the turn stops asking back. The real two-case fixture ("trực cuối tuần được phụ
#: cấp bao nhiêu", topic words truc · cuoi · tuan · phu · cap ⇒ bar 4 of 5) covers
#: 5 of 5 in BOTH sections, so the genuine ask-back is untouched.
TOPIC_MIN_RATIO = 2 / 3

#: Cap of the verbatim topic phrase quoted back in the R-5 refusal copy. Long
#: enough for "chính sách hỗ trợ mua máy tính xách tay", short enough that a
#: pasted paragraph can never become the refusal's subject line.
TOPIC_PHRASE_CHARS = 60

#: Punctuation trimmed off a word before it is folded into a token. Internal
#: characters are left alone so a document code keeps its shape.
TRIM = "()[]{}:;,-–—/\\\"'·…?!"

#: The sheet-row signature, **imported from the module that WRITES it**
#: (``knowledge/sheet_markdown.ROW_HEADING_RE``) rather than copied. A row of an
#: allowance grid is evidence, never a "case" (R-2): its heading names a sheet and
#: one row of it, which tells the employee nothing about whose case it is, and two
#: rows of the same sheet always "differ by a word" — which is exactly how three of
#: them became buttons in the 2026-10-15 incident.
#:
#: Why an import and not a format string: R-3 of ``kb-feedback-wave`` replaced the
#: row's ordinal label (``<sheet> · dòng 12``) with its KEY VALUE
#: (``<sheet> · Bảo vệ ca đêm``), so a consumer holding a copy of the old shape
#: would have silently stopped recognising rows — re-opening the hole. The
#: producer now owns both the builder and the matcher, and
#: ``test_kb_clarify_intent.py::test_the_row_marker_is_the_one_sheet_markdown_emits``
#: calls ``sheet_markdown._render_sheet`` itself, so a layout change breaks a test
#: instead of a guard.
SHEET_ROW_HEADING = sheet_markdown.ROW_HEADING_RE

#: Option labels are buttons — bounded so a long heading cannot break the layout.
LABEL_CHARS = 160


def words(text: str) -> list[str]:
    """Folded, punctuation-trimmed words of ``text``, IN ORDER and UNFILTERED.

    The shared bottom of every text rule here: :func:`tokens` filters it for
    HEADING comparison, :func:`topic_terms` filters it differently for QUESTION
    topics, and :func:`covers_topic` uses it raw. One splitter, so "what counts as
    a word" cannot drift between the three.
    """
    out: list[str] = []
    for raw in scope_mod.fold(text).replace("›", " ").replace(".", " ").split():
        token = raw.strip(TRIM)
        if token:
            out.append(token)
    return out


def tokens(text: str) -> set[str]:
    """Folded content words of ``text`` — structure words, numbers and short
    fragments removed, so what remains can only be CASE information."""
    return {
        token for token in words(text)
        if len(token) >= MIN_TOKEN and not token.isdigit()
        and token not in STRUCTURE
    }


def passage_words(text: str, path: str, title: str) -> set[str]:
    """Folded words a passage OFFERS the question: its text, section path and
    document title — what the composer is shown. The ONE definition, used by the
    evidence coverage features and by the ask-back's coverage-dominance rule
    (#2839), so "what a passage says" cannot drift between them."""
    return set(words(" ".join(p or "" for p in (text, path, title))))


def _marked(text: str) -> bool:
    """Does ``text`` carry Vietnamese tone/vowel marks (or ``đ``)?"""
    decomposed = unicodedata.normalize("NFD", text or "")
    return "đ" in decomposed.lower() or any(unicodedata.combining(c) for c in decomposed)


def _raw_words(text: str) -> set[str]:
    return {w.strip(TRIM) for w in unicodedata.normalize("NFC", (text or "").lower())
            .replace("›", " ").replace(".", " ").split()}


def shared_words(question: str, heading: str) -> set[str]:
    """Folded content tokens of ``question`` that ``heading`` also carries — WITH the
    tone marks when the question was typed with them (spec kb-role-clarify Rev 3).

    Folding is right for matching a question typed without marks ("ky thuat vien"),
    but it merges different words: "nhận" (receive) and "Nhân" (of "Nhân viên") both
    fold to ``nhan``, so "… thì nhận bao nhiêu tiền thưởng?" looked as if it named the
    sales-staff case (kind E2E U6/U7). A word the user typed WITH marks must match the
    heading's word with the same marks; a word typed without them ("ky thuat vien",
    even next to a marked "được") keeps folded matching.
    """
    folded = tokens(heading)
    raw_heading = _raw_words(heading)
    out: set[str] = set()
    for word in _raw_words(question):
        token = next(iter(words(word)), "")
        if token not in folded or token not in tokens(word):
            continue
        if not _marked(word) or word in raw_heading:
            out.add(token)
    return out


def topic_terms(question: str) -> frozenset[str]:
    """What the question is ABOUT (R-1): its folded words minus question words.

    Differs from :func:`tokens` on purpose — :data:`STRUCTURE` is NOT applied,
    because "phụ cấp", "quy định" and "văn bản" are structure noise when comparing
    two headings but are the SUBJECT when they appear in a question.
    """
    return frozenset(
        token for token in words(question)
        if len(token) >= MIN_TOKEN and not token.isdigit()
        and token not in TOPIC_STOP
    )


def covers_topic(text: str, terms: Collection[str]) -> bool:
    """Is ``text`` on the topic described by ``terms`` (R-1)?

    ``True`` when it contains EVERY term for a short question
    (:data:`TOPIC_SHORT_TERMS`) or at least :data:`TOPIC_MIN_RATIO` of them for a
    longer one. No terms ⇒ ``False``: a question made only of question words gives
    nothing to check topicality against, and an unverifiable candidate must not
    become a button (fail toward "do not ask back").
    """
    wanted = frozenset(terms)
    if not wanted:
        return False
    found = wanted & set(words(text))
    need = (len(wanted) if len(wanted) <= TOPIC_SHORT_TERMS
            else math.ceil(len(wanted) * TOPIC_MIN_RATIO))
    return len(found) >= need


#: Generic policy-KIND nouns (#2966 B07): "chính sách", "quy định" … name the kind of
#: document, never its subject — every policy title starts with one, so two of them
#: count as "on topic" for any question that also says "chính sách". Matched as a
#: whole two-word phrase (a lone "chính" or "sách" stays a topic word).
GENERIC_POLICY_NOUNS: tuple[str, ...] = (
    "chính sách", "quy định", "quy chế", "chế độ", "hướng dẫn", "quy trình",
)
_GENERIC_POLICY_FOLDED = frozenset(
    tuple(scope_mod.fold(p).split()) for p in GENERIC_POLICY_NOUNS)


def mark_key(word: str) -> str:
    """``word`` folded PLUS its Vietnamese marks as a sorted multiset — equal for two
    spellings of ONE word (old/new tone placement "hoà"/"hòa", any casing) and
    different for two words folding merges ("lương"/"lượng", "nghỉ"/"nghị")."""
    lowered = unicodedata.normalize("NFC", word or "").lower().strip(TRIM)
    decomposed = unicodedata.normalize("NFD", lowered)
    marks = sorted(c for c in decomposed if unicodedata.combining(c))
    return f"{scope_mod.fold(lowered)}|{''.join(marks)}{'đ' * lowered.count('đ')}"


def specific_topic(question: str) -> tuple[tuple[str, str | None], ...]:
    """The question's topic words that may decide whether a candidate is an OPTION:
    ``(folded token, mark key or None)`` per word, in order (#2966 B07).

    Stricter than :func:`topic_terms` in two ways, both only ever NARROWING:
    a word typed WITH marks must be met with the same marks (:func:`mark_key`;
    ``None`` = typed without marks, folded match — same policy as
    :func:`shared_words`), and the :data:`GENERIC_POLICY_NOUNS` phrases are dropped.
    """
    raw = [w.strip(TRIM) for w in unicodedata.normalize("NFC", question or "")
           .replace("›", " ").replace(".", " ").split()]
    raw = [w for w in raw if w]
    folded = [scope_mod.fold(w) for w in raw]
    skip: set[int] = set()
    for at in range(len(raw) - 1):
        if (folded[at], folded[at + 1]) in _GENERIC_POLICY_FOLDED:
            skip.update((at, at + 1))
    out: list[tuple[str, str | None]] = []
    for at, word in enumerate(raw):
        token = folded[at]
        if (at in skip or len(token) < MIN_TOKEN or token.isdigit()
                or _is_stop_word(word)):
            continue
        item = (token, mark_key(word) if _marked(word) else None)
        if item not in out:
            out.append(item)
    return tuple(out)


def on_topic(text: str, question: str) -> bool:
    """May ``text`` (a candidate's passages + title) be OFFERED as a choice for
    ``question``? The :func:`covers_topic` bar (all of a short topic, else
    :data:`TOPIC_MIN_RATIO`) over :func:`specific_topic` words. No specific word ⇒
    ``False`` — an unverifiable candidate is never a button (fail toward "do not
    ask back"; the turn then answers or refuses as before)."""
    wanted = specific_topic(question)
    if not wanted:
        return False
    plain = set(words(text))
    keyed = {mark_key(w) for w in _raw_words(text) if w}
    found = sum(1 for token, key in wanted if (key in keyed if key else token in plain))
    need = (len(wanted) if len(wanted) <= TOPIC_SHORT_TERMS
            else math.ceil(len(wanted) * TOPIC_MIN_RATIO))
    return found >= need


def offerable(cases: Iterable[Any], question: str) -> list[Any]:
    """The cases (``kb_branch.Section``-shaped: ``document_title``, ``path``, ``text``)
    that may become a BUTTON (#2966): :func:`on_topic` over title + path + passages.
    The one last gate of every option producer; it only ever NARROWS."""
    return [c for c in cases
            if on_topic(f"{c.document_title}\n{c.path}\n{c.text}", question)]


def is_row(heading: str) -> bool:
    """Is ``heading`` one ROW of an ingested spreadsheet (R-2)?

    See :data:`SHEET_ROW_HEADING`. The decision is delegated to the producer
    (:func:`services.runtime.knowledge.sheet_markdown.is_row_label`); this
    function owns only the FOLDING, which is what makes the check immune to
    diacritics and casing. Checked on the section's readable heading, which falls
    back to its ``section_path`` — both carry the row separator, so one test
    covers a row whose first chunk line is a heading and one whose is a cell list.
    """
    return sheet_markdown.is_row_label(scope_mod.fold(heading))


#: Clause punctuation: a word that STARTS or ENDS on one sits on a phrase
#: boundary ("(lap top)", "…, còn", "PC: nộp …"), so a quoted span stops there.
_CLAUSE_MARKS = "()[]{},;:/\\.?!…"


def _is_stop_word(raw: str) -> bool:
    """Is the typed word ``raw`` a :data:`TOPIC_STOP_WORDS` entry?

    Compared on the word AS TYPED when it carries marks, and folded only when it
    was typed without any (same policy as :func:`shared_words`): folding merges
    distinct words, and the merge that broke #2818 is "máy" (machine, the head of
    "máy tính xách tay") onto "mấy" (how many) — the refusal quoted "tính xách tay
    lap top". "thẻ"/"thế", "tối"/"tôi", "bán"/"bạn", "chi"/"chị", "nửa"/"nữa" are the
    same trap.
    """
    word = unicodedata.normalize("NFC", raw).lower().strip(TRIM)
    if _marked(word):
        return word in _TOPIC_STOP_MARKED
    return scope_mod.fold(word) in TOPIC_STOP


def topic_phrase(question: str) -> str:
    """The question's topic as a VERBATIM phrase, for the R-5 refusal ("… chưa
    thấy chỗ nào nói rõ **về nghỉ phép năm**"), or ``""``.

    The phrase is one whole SPAN of the user's own sentence between two phrase
    boundaries — sentence start/end, a :data:`TOPIC_STOP_WORDS` word, a token
    carrying a DIGIT (a figure quoted back inside a refusal would read as a claim
    about that figure) or clause punctuation (:data:`_CLAUSE_MARKS`). Of those
    spans, the one holding the most topic words wins (the first on a tie). Never a
    re-assembly of scattered words: joining "nghỉ phép năm" with a later "ngày"
    would read as "nghỉ phép năm ngày" (five days' leave).

    Every word inside the span is kept, short syllables included (#2818): the
    previous "longest run of TERMS" rule trimmed edge words too short to be a term,
    which cut Vietnamese compounds in half — "PC đi lại nộp hồ sơ" became "đi lại
    nộp" (both ends lost) — so a span now ends only where the SENTENCE has a
    boundary, never inside a word group.

    ``""`` (⇒ the caller keeps the generic refusal) when no span holds a topic
    word, when the question carries no Vietnamese marks at all (an unmarked "may"
    cannot be told apart from "máy", so a boundary there is a guess), or when the
    span carries anything but letters, digits, spaces and hyphens or is longer than
    :data:`TOPIC_PHRASE_CHARS` — a refusal must never become a channel for echoing
    arbitrary text back.
    """
    terms = topic_terms(question)
    if not terms or not _marked(question):
        return ""
    sentinel = Redactor().validate_no_leftover_tokens
    spans: list[list[str]] = [[]]
    leads: list[bool] = []  # per filled span: does it start on the question's 1st word?
    # #2879: per span — is it bounded by a FIGURE ("nhân viên làm | 7 | năm")? A
    # figure may sit inside a word group ("làm 7 năm"), so such a span can be half
    # of one; it only loses a TIE (below), never to a span holding more topic words.
    cut: list[bool] = [False]
    for at, raw in enumerate((question or "").split()):
        word = raw.strip(TRIM)
        folded = words(word)
        token = folded[0] if folded else ""
        if raw[0] in _CLAUSE_MARKS and spans[-1]:
            spans.append([])
            cut.append(False)
        if sentinel(raw):
            # #2822: a redaction sentinel («NAME_1») stands where personal data was
            # — a phrase BOUNDARY: never quoted, never glued to its neighbours.
            if spans[-1]:
                spans.append([])
                cut.append(False)
            continue
        # A word carrying markup stays IN the span, so the character check below
        # rejects that span whole rather than quoting what surrounds it.
        unsafe = not all(ch.isalnum() or ch == "-" for ch in word)
        figure = bool(token) and not unsafe and any(ch.isdigit() for ch in token)
        if not token or figure or _is_stop_word(word):
            if spans[-1]:
                cut[-1] = cut[-1] or figure
                spans.append([])
                cut.append(False)
            cut[-1] = cut[-1] or figure
            continue
        if not spans[-1]:
            leads.append(at == 0)
        spans[-1].append(word)
        if raw[-1] in _CLAUSE_MARKS:
            spans.append([])
            cut.append(False)

    def held(span: list[str]) -> int:
        return sum(1 for w in span if (words(w) or [""])[0] in terms)

    filled = [span for span in spans if span]
    whole = [not c for span, c in zip(spans, cut) if span]
    if not filled:
        return ""
    best_at = max(range(len(filled)), key=lambda i: (held(filled[i]), whole[i]))
    best = filled[best_at]
    if not held(best):
        return ""
    phrase = " ".join(best).strip()
    if not phrase or len(phrase) > TOPIC_PHRASE_CHARS:
        return ""
    if not all(ch.isalnum() or ch in " -" for ch in phrase):
        return ""
    head = best[0]
    if leads[best_at] and head.isalpha() and head[1:].islower():
        # Mid-sentence in the refusal copy, so "Nghỉ phép năm" → "nghỉ phép năm";
        # an acronym ("FPT Care", "PC") keeps its own casing, and so does a capital
        # the employee typed MID-sentence — that is a proper noun, not sentence case
        # (#2822: "Anh Trần …" was quoted as "trần …").
        phrase = phrase[0].lower() + phrase[1:]
    return phrase


#: Leading NUMBERING ("Điều 4.", "Mục 2:", "III.", "a)") — never "Mục" of "Mục đích".
_NUMBERING_RE = re.compile(
    r"^\s*(?:(?:điều|chương|khoản|mục|phần|tiết|điểm|phụ lục)\s+)?"
    r"(?:\d+(?:\.\d+)*|[ivxlc]+|[a-zđ](?=[.)]))[.):]?\s+", re.IGNORECASE)


def heading_words(heading: str) -> list[str]:
    """``heading``'s words without its leading numbering — whole words, never a
    syllable dropped from inside a compound (#2982: "Mục đích" → "đích")."""
    return _NUMBERING_RE.sub("", heading or "", count=1).split()


def trim_common_run(raws: Sequence[list[str]]) -> list[list[str]]:
    """Drop the run every word list starts / ends with (case-insensitive, diacritics
    KEPT — folding made "Nội dung" end like "áp dụng", #2982); remainders verbatim."""
    folded = [[unicodedata.normalize("NFC", w).casefold() for w in r] for r in raws]
    shortest = min(len(f) for f in folded)
    head = 0
    while head < shortest and len({f[head] for f in folded}) == 1:
        head += 1
    tail = 0
    while (tail < shortest - head
           and len({f[len(f) - 1 - tail] for f in folded}) == 1):
        tail += 1
    return [r[head:len(r) - tail] for r in raws]


def distinguishing_label(heading: str, shared: Collection[str]) -> str:
    """R-3: ``heading`` minus everything it SHARES with the other cases.

    "Điều 4. Phụ cấp trực cuối tuần cho nhân sự chính thức" against "Điều 8. Phụ
    cấp trực cuối tuần cho cộng tác viên thời vụ" ⇒ "nhân sự chính thức" /
    "cộng tác viên thời vụ": the words the employee actually chooses between,
    verbatim and in order, with the numbering and the shared subject removed.

    Kept word-wise (never re-phrased) so the label is always a substring sequence
    of the document's own heading; ``""`` when nothing survives, which the caller
    treats as "fall back to the full heading".
    """
    drop = frozenset(shared)
    kept: list[str] = []
    for raw in (heading or "").split():
        word = raw.strip(TRIM)
        folded = words(word)
        if not word or not folded:
            continue
        token = folded[0]
        if token.isdigit() or word.lower() in STRUCTURE_LABEL or token in drop:
            continue
        kept.append(word)
    return " ".join(kept).strip()[:LABEL_CHARS]


__all__ = [
    "LABEL_CHARS", "MIN_TOKEN", "SHEET_ROW_HEADING", "STRUCTURE", "STRUCTURE_LABEL",
    "TOPIC_MIN_RATIO", "TOPIC_PHRASE_CHARS", "TOPIC_SHORT_TERMS", "TOPIC_STOP",
    "TOPIC_STOP_WORDS",
    "GENERIC_POLICY_NOUNS",
    "TRIM", "covers_topic", "distinguishing_label", "heading_words", "is_row", "mark_key", "offerable", "on_topic",
    "passage_words", "shared_words", "specific_topic",
    "tokens",
    "topic_phrase", "topic_terms", "trim_common_run", "words",
]
