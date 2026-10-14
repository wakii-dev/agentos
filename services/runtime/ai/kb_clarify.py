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
precisely) and the verifier still guards correctness. All five conditions must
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
   question. A term in the question means the user already disambiguated.

Condition 5 is what keeps the existing single-section E2E answering: two "Điều N"
headings differ only by a number, which is dropped, so there are no
discriminating terms and the turn answers normally.

Budget (R-31): a question may be asked back at most :data:`MAX_CLARIFY` times in
a row (scope ask-backs included — from the user's side both are "the bot asked
again"). The next one would be the 6th, so the turn stops with a contact hint
instead, which is also what keeps a mis-tuned rule from looping forever.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from . import kb_scope as scope_mod

#: Max consecutive bot ask-backs since the last answered turn (R-31 "tối đa 5
#: lần"). The 6th would-be ask-back becomes an ``abstained`` contact hint.
MAX_CLARIFY = 5

#: ``kb_message.verdict`` values that count as "the bot asked again".
ASK_BACK_VERDICTS = ("needs_scope", "needs_clarify")

#: Condition 2/3 thresholds.
MIN_SECTIONS = 2
SCORE_RATIO = 0.9

#: Closed option lists stay readable; sections beyond this are dropped (the user
#: can always ask more precisely).
MAX_OPTIONS = 4

#: Folded Vietnamese document-structure words + generic filler. Carrying no case
#: information, they must never make two headings look "different".
_STRUCTURE = frozenset({
    "dieu", "chuong", "khoan", "muc", "phan", "phu", "luc", "tiet", "diem",
    "bang", "bieu", "mau", "so", "thu", "tu", "quy", "dinh", "quyet", "trinh",
    "van", "ban", "noi", "dung", "chung", "khac", "va", "hoac", "cua", "cho",
    "ve", "theo", "tai", "trong", "voi", "la", "cac", "nhung", "tren", "duoi",
})

#: Below this a token is noise once diacritics are gone ("ca", "ke", …).
_MIN_TOKEN = 3

#: Option labels are buttons — bounded so a long heading cannot break the layout.
LABEL_CHARS = 160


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


def _tokens(text: str) -> set[str]:
    """Folded content words of ``text`` — structure words, numbers and short
    fragments removed, so what remains can only be CASE information."""
    out: set[str] = set()
    for raw in scope_mod.fold(text).replace("›", " ").replace(".", " ").split():
        token = raw.strip("()[]{}:;,-–—/\\\"'")
        if len(token) < _MIN_TOKEN or token.isdigit() or token in _STRUCTURE:
            continue
        out.add(token)
    return out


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
    something DIFFERENT, and its heading distinguishes it in both directions
    (each side has a word the other lacks). If any of those distinguishing words
    appears in the question the user has already chosen, so the turn answers
    instead of asking — that check is global, because naming one case rules out
    the ambiguity for the whole turn.
    """
    sections = _group(hits)
    if sections is None or len(sections) < MIN_SECTIONS:
        return ()
    top = sections[0]
    if top.score <= 0:
        return ()
    asked = _tokens(question)
    top_terms = _tokens(top.heading)
    rivals: list[_Section] = []
    for section in sections[1:]:
        if section.score < SCORE_RATIO * top.score:
            continue
        if _normalised(section.text) == _normalised(top.text):
            continue
        terms = _tokens(section.heading)
        only_top, only_rival = top_terms - terms, terms - top_terms
        if not only_top or not only_rival:
            continue
        if (only_top | only_rival) & asked:
            return ()  # the question already names the distinguishing case
        rivals.append(section)
    if not rivals:
        return ()
    chosen = [top, *rivals][:MAX_OPTIONS]
    return tuple(
        ClarifyOption(s.section_id, s.heading or s.document_title, s.document_title)
        for s in chosen
    )


def restrict(
    hits: Sequence[dict[str, Any]], section_id: int,
) -> list[dict[str, Any]]:
    """Hits of ONE section — how a picked option narrows the evidence.

    This NARROWS an already ACL-filtered result set (``knowledge.search`` applied
    tenant + audience + effectivity in SQL), so a forged ``section_id`` simply
    matches nothing and the turn refuses for lack of evidence. It never widens
    access, and the retrieval ACL is not re-implemented here.
    """
    try:
        wanted = int(section_id)
    except (TypeError, ValueError):
        return []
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
    "ASK_BACK_VERDICTS", "MAX_CLARIFY", "MAX_OPTIONS", "MIN_SECTIONS", "SCORE_RATIO",
    "ClarifyOption", "detect", "exhausted", "options_from_rows", "restrict",
]
