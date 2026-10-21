"""R-31 — bounded ask-back when one scope holds SEVERAL cases (T-24).

Stage S asks back when the answer differs by *business unit*. This module covers
the other ambiguity: inside ONE resolved scope the evidence comes from two
different **sections** that describe different CASES ("nhân viên chính thức" vs
"cộng tác viên"), and the question does not say which one. Picking the better-
ranked section would be a guess, so the assistant offers a closed list of
section headings — ``verdict = needs_clarify``.

The rule is DETERMINISTIC (rules.md §0 Validation — never "ask the model if
it is ambiguous") and deliberately CONSERVATIVE: a false ask-back is worse than a
missed one, because the user already has a usable answer path (asking again more
precisely) and the verifier still guards correctness. All SEVEN conditions must
hold:

1. every hit carries a ``section_id`` — unlabelled/legacy chunks never clarify;
2. the hits span at least :data:`MIN_SECTIONS` distinct LABELLED sections (a flat
   document's preamble has no heading, so it is evidence but never a choice);
3. the rival section's best RRF score is within :data:`SCORE_RATIO` of the top
   section's — a clear winner is not an ambiguity;
4. the two sections' passages are not the same text (identical content cannot
   produce two different answers);
5. both headings carry a **discriminating term** — a folded word in one heading
   and not the other, after dropping structure words ("Điều", "Chương",
   "Khoản"), pure numbers and stopwords — and NONE of those terms appears in the
   question. A term in the question means the user already disambiguated;
6. **(R-1) every candidate is ON THE QUESTION'S TOPIC** — its passages contain
   the question's topic words (:func:`covers_topic`). A section that merely
   shares a word by accident is evidence, never a "case";
7. **(R-2) no candidate is a spreadsheet ROW** (:func:`is_spreadsheet_row`): one
   line of an allowance grid is not a "case" the employee can recognise as
   theirs.

Condition 5 is what keeps the existing single-section E2E answering: two "Điều N"
headings differ only by a number, which is dropped, so there are no
discriminating terms and the turn answers normally.

Conditions 6 and 7 are the 2026-10-15 CI incident (spec
``docs/specs/kb-clarify-intent-first.html``). "Nghỉ phép năm được mấy ngày?" on a
tenant whose KB has NO annual-leave document was asked back with four "cases":
three spreadsheet rows that happen to contain the word "ngày"/"nghỉ" (a salary
formula, a security-guard roster, a union condolence line) and the *effectivity
clause* of a laptop-purchase policy. Every one of them cleared conditions 1-5,
because a row heading (``<sheet> · dòng N``) always differs from another row's by
a word, and nothing checked that the section was about annual leave at all. The
right behaviour for that turn is to say the KB has nothing on the topic (R-5
copy, :func:`topic_phrase`), not to make the employee pick from search results.

How the OPTIONS read (R-3): the button is the case's **distinguishing words**
("nhân sự chính thức"), i.e. the heading minus everything it shares with the
other cases, with the document title as the secondary note —
:func:`_distinguishing_label`. A sheet name, a row number or "Điều 7" is never a
primary label. And every ask-back carries an ESCAPE option
(:data:`ESCAPE_SECTION_ID`, R-4) so a user who recognises none of the cases is
never stuck.

Budget (R-31): a question may be asked back at most :data:`MAX_CLARIFY` times in
a row (scope ask-backs included — from the user's side both are "the bot asked
again"). The next one would be the 6th, so the turn stops with a contact hint
instead, which is also what keeps a mis-tuned rule from looping forever.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from . import kb_persona as persona
from . import kb_scope as scope_mod
from .kb_clarify_terms import (
    LABEL_CHARS,
    SHEET_ROW_HEADING,
    TOPIC_MIN_RATIO,
    TOPIC_PHRASE_CHARS,
    TOPIC_SHORT_TERMS,
    covers_topic,
    distinguishing_label,
    topic_phrase,
    topic_terms,
)
from .kb_clarify_terms import is_row as is_spreadsheet_row
from .kb_clarify_terms import tokens as _tokens

#: Max consecutive bot ask-backs since the last answered turn (R-31 "tối đa 5
#: lần"). The 6th would-be ask-back becomes an ``abstained`` contact hint.
MAX_CLARIFY = 5

#: ``kb_message.verdict`` values that count as "the bot asked again".
ASK_BACK_VERDICTS = ("needs_scope", "needs_clarify")

#: Condition 2/3 thresholds.
MIN_SECTIONS = 2
SCORE_RATIO = 0.9

#: Closed option lists stay readable; sections beyond this are dropped (the user
#: can always ask more precisely). The R-4 escape option is appended ON TOP of
#: this cap, so a turn shows at most ``MAX_OPTIONS + 1`` buttons.
MAX_OPTIONS = 4

#: R-7 (wave 2, N9 / E-14) — an ask-back needs at least this many REAL choices.
#:
#: 9 of the 23 real ``clarify_asked`` turns went out with ``clarify_options =
#: []``: the assistant said "which one do you mean?" and offered nothing, which
#: the employee cannot answer. One option is the same defect wearing a button.
#: :func:`may_ask` is the gate every ask-back site passes through.
MIN_REAL_OPTIONS = 2

#: ``section_id`` of the R-4 escape option ("none of these cases"). Picked back by
#: the FE through the SAME ``ChatBody.section_id`` field as a real choice — no new
#: endpoint, no new field (spec §Design) — and recognised by :func:`restrict`,
#: which then keeps ALL the scope's evidence instead of narrowing to one section.
#:
#: Value = ``2**53 - 1`` = JavaScript's ``Number.MAX_SAFE_INTEGER``, chosen so the
#: sentinel (a) round-trips through JSON/JS without precision loss, (b) satisfies
#: the route's ``Field(ge=1)`` validator, and (c) can never collide with a real
#: ``kb_section.id`` (a BIGSERIAL would have to issue 9·10¹⁵ rows first). The FE
#: mirror is ``ui-v2/src/lib/kbTypes.ts :: CLARIFY_ESCAPE_SECTION_ID`` — change
#: both sides together.
ESCAPE_SECTION_ID = 2**53 - 1

# The deterministic TEXT rules (what a word is, what a question is ABOUT,
# whether a heading is a spreadsheet row, what distinguishes one case from the
# others) live in :mod:`kb_clarify_terms` — an internal 500-LOC split, re-exported
# above so ``kb_clarify.*`` stays the ONE import surface for callers and tests.


@dataclass(frozen=True)
class ClarifyOption:
    """One closed choice. Pinned FE↔BE shape of ``done.data.clarify_options[]``
    (and of the ``kb_message.clarify_options`` JSONB rows)."""

    section_id: int
    label: str
    document_title: str

    def as_option(self) -> dict[str, Any]:
        return {
            "section_id": self.section_id,
            "label": self.label,
            "document_title": self.document_title,
        }


@dataclass
class _Section:
    """Accumulated evidence for one section (internal)."""

    section_id: int
    score: float
    path: str
    document_title: str
    text: str
    first_chunk_id: int
    first_line: str

    @property
    def heading(self) -> str:
        """The human heading of the section — "Điều 4. Phụ cấp … chính thức".

        ``section_path`` is only the structural ladder ("Điều 4"), which carries
        no case information; the readable heading is the FIRST LINE of the
        section's first chunk (``structure.split_sections`` keeps the marker line
        inside the body). It is used only when it demonstrably IS that line —
        i.e. it opens with the path's last label — so body prose can never be
        mistaken for a heading.
        """
        line = self.first_line.lstrip("#").strip()
        last = self.path.split("›")[-1].strip()
        if line and last and scope_mod.fold(line).startswith(scope_mod.fold(last)):
            return line[:LABEL_CHARS]
        return self.path[:LABEL_CHARS]

    @property
    def is_row(self) -> bool:
        """R-2 — this "section" is one data row of an ingested spreadsheet."""
        return is_spreadsheet_row(self.heading)


#: Alias kept because the label rule is part of THIS module's contract (R-3)
#: even though the string work lives in the sibling split.
_distinguishing_label = distinguishing_label


def escape_option() -> ClarifyOption:
    """The R-4 way out, appended to EVERY ask-back.

    Recognising none of the cases must not be a dead end: picking this sends
    :data:`ESCAPE_SECTION_ID` back through the existing ``section_id`` field,
    :func:`restrict` then keeps the whole scope's evidence, and the cascade
    answers from the best of it — without asking again (the turn is
    section-pinned, so :func:`detect` is not consulted a second time).
    """
    return ClarifyOption(ESCAPE_SECTION_ID, persona.CLARIFY_ESCAPE_LABEL, "")


def is_escape(section_id: Any) -> bool:
    """Is ``section_id`` the R-4 escape sentinel (and not a real section)?"""
    try:
        return int(section_id) == ESCAPE_SECTION_ID
    except (TypeError, ValueError):
        return False


def _group(hits: Sequence[dict[str, Any]]) -> list[_Section] | None:
    """Labelled sections, best-score first.

    ``None`` means "never ask back" (condition 1): a hit without a ``section_id``
    cannot be offered as a choice, and offering only SOME of the evidence would
    hide a case from the user. Sections with an empty ``section_path`` (a flat
    document's preamble) stay in the evidence set but are not CANDIDATES — a
    button needs a label, and an unlabelled block is not a "case".
    """
    acc: dict[int, _Section] = {}
    for hit in hits or ():
        raw = hit.get("section_id")
        if raw is None:
            return None
        try:
            section_id = int(raw)
            chunk_id = int(hit.get("chunk_id") or 0)
            score = float(hit.get("score") or 0.0)
        except (TypeError, ValueError):
            return None
        path = str(hit.get("section_path") or "").strip()
        if not path:
            continue
        text = str(hit.get("text") or "")
        first_line = text.splitlines()[0].strip() if text.strip() else ""
        found = acc.get(section_id)
        if found is None:
            acc[section_id] = _Section(
                section_id, score, path, str(hit.get("title") or "").strip(),
                text, chunk_id, first_line,
            )
            continue
        found.text = f"{found.text}\n{text}"
        found.score = max(found.score, score)
        if chunk_id and chunk_id < found.first_chunk_id:
            found.first_chunk_id, found.first_line = chunk_id, first_line
    return sorted(acc.values(), key=lambda s: (-s.score, s.section_id))


def _normalised(text: str) -> str:
    return " ".join(scope_mod.fold(text).split())


def detect(
    hits: Sequence[dict[str, Any]], *, question: str,
) -> tuple[ClarifyOption, ...]:
    """The closed option list for a ``needs_clarify`` ask-back, or ``()``.

    ``hits`` must be the lexically-supported retrieval hits of ONE resolved
    scope, each enriched with ``section_id`` (see
    ``kb_answer_stages.annotate_sections``). Pure function — unit-testable
    without a DB.

    A rival section qualifies only if it is score-tied with the best one, says
    something DIFFERENT, is ON THE QUESTION'S TOPIC (R-1), is not a spreadsheet
    row (R-2), and its heading distinguishes it in both directions (each side has
    a word the other lacks). If any of those distinguishing words appears in the
    question the user has already chosen, so the turn answers instead of asking —
    that check is global, because naming one case rules out the ambiguity for the
    whole turn.

    The top section is scored over ALL labelled sections, INCLUDING rows: dropping
    a row from the candidate set must never promote a weaker section to "top" and
    thereby create an ambiguity that did not exist. Every new condition can only
    ever NARROW when the assistant asks back (spec §Design, Autonomous Decisions).
    """
    sections = _group(hits)
    if sections is None or len(sections) < MIN_SECTIONS:
        return ()
    top = sections[0]
    if top.score <= 0:
        return ()
    if top.is_row:
        # R-2: the BEST evidence is a grid row. Whatever the lower-ranked prose
        # sections are, this turn is not a choice between cases — answer or refuse.
        return ()
    terms = topic_terms(question)
    if not covers_topic(top.text, terms):
        return ()  # R-1 — including "no topic words at all" (see covers_topic)
    asked = _tokens(question)
    top_terms = _tokens(top.heading)
    rivals: list[_Section] = []
    for section in sections[1:]:
        if section.is_row:
            continue  # R-2
        if section.score < SCORE_RATIO * top.score:
            continue
        if _normalised(section.text) == _normalised(top.text):
            continue
        if not covers_topic(section.text, terms):
            continue  # R-1
        terms_rival = _tokens(section.heading)
        only_top, only_rival = top_terms - terms_rival, terms_rival - top_terms
        if not only_top or not only_rival:
            continue
        if (only_top | only_rival) & asked:
            return ()  # the question already names the distinguishing case
        rivals.append(section)
    if not rivals:
        return ()
    chosen = [top, *rivals][:MAX_OPTIONS]
    # R-3: what the cases have in COMMON is not a choice — strip it from every
    # label so the button reads as the case ("nhân sự chính thức"), not as a
    # search result ("Điều 4. Phụ cấp trực cuối tuần cho …").
    shared = set.intersection(*(_tokens(s.heading) for s in chosen))
    options = [
        ClarifyOption(
            s.section_id,
            _distinguishing_label(s.heading, shared) or s.heading or s.document_title,
            s.document_title,
        )
        for s in chosen
    ]
    options.append(escape_option())  # R-4 — never a dead end
    return tuple(options)


def real_options(
    options: Sequence[ClarifyOption] | None,
) -> tuple[ClarifyOption, ...]:
    """The CHOICES in an option list — the R-4 escape ("none of these") removed.
    The escape is a way out, not a case: counting it would let a one-case
    "choice" look like two."""
    return tuple(o for o in options or () if not is_escape(o.section_id))


def may_ask(options: Sequence[ClarifyOption] | None) -> bool:
    """R-7 — may the assistant emit a ``needs_clarify`` frame with ``options``?

    ``True`` only with at least :data:`MIN_REAL_OPTIONS` real choices. Every
    ask-back site asks this BEFORE building the frame; when it is ``False`` the
    turn must do something the employee can act on instead — answer, or say what
    is missing (:func:`topic_phrase` names the subject in that refusal).
    """
    return len(real_options(options)) >= MIN_REAL_OPTIONS


def topics(
    hits: Sequence[dict[str, Any]], *, question: str,
) -> tuple[ClarifyOption, ...]:
    """#19 — the question matches several DOCUMENTS; ask which one, or ``()``.

    Feedback #19: the store often DOES hold candidates, they just span different
    subjects, so "chưa tìm thấy" is both wrong and unhelpful.

    :func:`detect` asks WITHIN one document (which *case*?); this asks ACROSS
    documents (which *policy*?) and only where the turn would otherwise refuse,
    so the narrower question always wins and this never pre-empts it.

    Conditions — the wave-1 topic gate is KEPT, which is what stops the "trick
    ask-back" of the 2026-10-15 incident (four search results offered as "cases"
    for a topic the KB had nothing on):

    1. the question says what it is about (:func:`topic_terms` non-empty);
    2. a document qualifies only if its retrieved passages are ON THAT TOPIC
       (:func:`covers_topic`) — a chance word match is evidence, never a choice;
    3. a spreadsheet ROW passage (:func:`is_spreadsheet_row`) never qualifies a
       document: one line of an allowance grid is not a recognisable subject;
    4. at least :data:`MIN_REAL_OPTIONS` documents qualify;
    5. the question does not already name exactly one of them.

    The button is the document's TITLE, so this list cannot leak a cell
    coordinate (R-5 / V-6). Pure function: no DB, no turn, no model.
    """
    terms = topic_terms(question)
    if not terms:
        return ()
    found: dict[int, _Topic] = {}
    for hit in hits or ():
        _accumulate(found, hit)
    qualified = [
        topic for topic in found.values()
        if topic.title and topic.section_id is not None
        and covers_topic(topic.text, terms)
    ]
    if len(qualified) < MIN_REAL_OPTIONS:
        return ()
    named = [t for t in qualified if _tokens(t.title) & _tokens(question)]
    if len(named) == 1:
        return ()  # the question already names one subject
    qualified.sort(key=lambda t: (-t.score, t.document_id))
    options = [
        ClarifyOption(int(t.section_id), t.title, "")
        for t in qualified[:MAX_OPTIONS] if t.section_id is not None
    ]
    options.append(escape_option())  # R-4 — never a dead end
    return tuple(options)


@dataclass
class _Topic:
    """One DOCUMENT's evidence in the pool (internal, #19).

    ``section_id`` is the document's best-scoring non-row passage: an option is a
    document, but the answer travels back on ``section_id``
    (``ChatBody.section_id`` — no new endpoint, no new field) and :func:`restrict`
    narrows by it, so the next turn lands in the right document.
    """

    document_id: int
    score: float
    title: str
    text: str
    section_id: int | None


def _accumulate(found: dict[int, _Topic], hit: dict[str, Any]) -> None:
    """Fold one hit into its document's :class:`_Topic` (condition 3 applied)."""
    try:
        document_id = int(hit.get("document_id"))
        section_id = int(hit.get("section_id"))
        score = float(hit.get("score") or 0.0)
    except (TypeError, ValueError):
        return
    body = str(hit.get("text") or "")
    if not body.strip() or is_spreadsheet_row(str(hit.get("section_path") or "")):
        return
    known = found.get(document_id)
    if known is None:
        found[document_id] = _Topic(
            document_id, score, str(hit.get("title") or "").strip(), body, section_id)
        return
    known.text = f"{known.text}\n{body}"
    if score > known.score:
        known.score, known.section_id = score, section_id


def restrict(
    hits: Sequence[dict[str, Any]], section_id: int,
) -> list[dict[str, Any]]:
    """Hits of ONE section — how a picked option narrows the evidence.

    This NARROWS an already ACL-filtered result set (``knowledge.search`` applied
    tenant + audience + effectivity in SQL), so a forged ``section_id`` simply
    matches nothing and the turn refuses for lack of evidence. It never widens
    access, and the retrieval ACL is not re-implemented here.

    :data:`ESCAPE_SECTION_ID` (R-4, "none of these cases") is the one id that does
    NOT narrow: it keeps the scope's evidence exactly as retrieved, so the turn
    answers from the best passage available. That is still no wider than what this
    asker's own retrieval returned — the sentinel adds no row — and it cannot
    loop, because a section-pinned turn never consults :func:`detect` again.
    """
    try:
        wanted = int(section_id)
    except (TypeError, ValueError):
        return []
    if wanted == ESCAPE_SECTION_ID:
        return list(hits or ())
    out: list[dict[str, Any]] = []
    for hit in hits or ():
        raw = hit.get("section_id")
        if raw is None:
            continue
        try:
            if int(raw) == wanted:
                out.append(hit)
        except (TypeError, ValueError):
            continue
    return out


def exhausted(ask_back_count: int) -> bool:
    """True when another ask-back would be the (MAX_CLARIFY + 1)-th in a row."""
    try:
        return int(ask_back_count) >= MAX_CLARIFY
    except (TypeError, ValueError):
        return False


def options_from_rows(rows: Iterable[Any] | None) -> tuple[ClarifyOption, ...]:
    """Rehydrate options from the ``kb_message.clarify_options`` JSONB column, so
    a reopened transcript offers exactly the same buttons it showed live."""
    out: list[ClarifyOption] = []
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        try:
            section_id = int(row["section_id"])
        except (KeyError, TypeError, ValueError):
            continue
        out.append(ClarifyOption(
            section_id,
            str(row.get("label") or ""),
            str(row.get("document_title") or ""),
        ))
    return tuple(out)


__all__ = [
    "ASK_BACK_VERDICTS", "ESCAPE_SECTION_ID", "LABEL_CHARS", "MAX_CLARIFY",
    "MAX_OPTIONS", "MIN_REAL_OPTIONS", "MIN_SECTIONS", "SCORE_RATIO",
    "SHEET_ROW_HEADING", "TOPIC_MIN_RATIO", "TOPIC_PHRASE_CHARS",
    "TOPIC_SHORT_TERMS",
    "ClarifyOption", "covers_topic", "detect", "escape_option", "exhausted",
    "is_escape", "is_spreadsheet_row", "may_ask", "options_from_rows",
    "real_options", "restrict", "topic_phrase", "topic_terms", "topics",
]
