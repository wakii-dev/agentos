"""BRANCHES of a candidate pool — the ONE place that decides "which case is this?"
(spec ``docs/specs/kb-role-clarify-conflict-precision.html`` R-1, R-2, R-4).

A *branch* is one candidate section of the turn's evidence that describes a
DIFFERENT case of the same topic: "Thưởng FriendSell nhân viên bán thuốc" vs
"Thưởng FriendSell tư vấn dịch vụ khách hàng", "nhân sự chính thức" vs "cộng tác
viên". Nothing here knows a role, a job title or a store type: a branch is
whatever the candidates' HEADINGS distinguish, so the same rule serves job
titles, store kinds, probation vs permanent… (rules.md §3.2 — no per-case list).

Three consumers, one definition:

* :func:`services.runtime.ai.kb_clarify.detect` — the question names no branch
  and two or more are score-tied ⇒ ask back (R-31; R-2 extends it ACROSS
  documents, because the branch heading is ``title › section heading``);
  :func:`competing` then drops candidates that are not real cases of the question
  (#2839: title off the topic across documents, or strictly less coverage);
* :func:`narrow_named` — the question names a branch ⇒ the evidence is NARROWED
  to that branch plus neutral sections, so the composer can no longer answer
  "nhân viên bán thuốc" from the TVDVKH document (R-1, CI 2026-10-29);
* :func:`evidence_document_ids` — which documents are actually the BASIS of this
  turn, so a ``kb_conflict`` between two off-topic documents that merely
  surfaced in the pool does not block it (R-4).

Pure functions over hit dicts — no DB, no model. The text rules (what a word is,
what a question is about, what a row is) are :mod:`kb_clarify_terms`, reused
verbatim, never re-implemented.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Collection, Iterable, Sequence

from . import kb_scope as scope_mod
from .kb_clarify_terms import (
    LABEL_CHARS,
    covers_topic,
    distinguishing_label,
    is_row,
    passage_words,
    shared_words,
    tokens,
    topic_terms,
    words,
)

#: R-31 condition 2 — an ambiguity needs at least this many labelled sections.
MIN_SECTIONS = 2

#: R-31 condition 3 — a rival must score within this ratio of the top section to
#: be offered as a CHOICE. Applies to the ask-back only: when the question
#: NAMES a branch (:func:`narrow_named`) the named section is honoured even if it
#: ranked lower — the user said which case, ranking does not overrule that
#: (spec Autonomous Decisions AD-1).
SCORE_RATIO = 0.9

#: Separator between a document title and a section heading in a branch heading.
#: The same glyph ``section_path`` uses, so :func:`kb_clarify_terms.words` splits it.
HEADING_SEP = " › "

Covers = Callable[[str, Collection[str]], bool]
IsRow = Callable[[str], bool]


def heading_of(path: str, first_line: str) -> str:
    """The human heading of a section — "Điều 4. Phụ cấp … chính thức".

    ``section_path`` is only the structural ladder ("Điều 4"); the readable
    heading is the FIRST LINE of the section's first chunk
    (``structure.split_sections`` keeps the marker line inside the body). It is
    used only when it demonstrably IS that line — it opens with the path's last
    label — so body prose can never be mistaken for a heading.
    """
    line = (first_line or "").lstrip("#").strip()
    last = (path or "").split("›")[-1].strip()
    if line and last and scope_mod.fold(line).startswith(scope_mod.fold(last)):
        return line[:LABEL_CHARS]
    return (path or "")[:LABEL_CHARS]


def _first_line(text: str) -> str:
    return text.splitlines()[0].strip() if text.strip() else ""


@dataclass
class Section:
    """Accumulated evidence for one section of the pool."""

    section_id: int
    document_id: int | None
    score: float
    path: str
    document_title: str
    text: str
    first_chunk_id: int
    first_line: str

    @property
    def heading(self) -> str:
        return heading_of(self.path, self.first_line)

    @property
    def branch_heading(self) -> str:
        """``title › heading`` — what distinguishes this case from the others.

        Sections of ONE document share the title, so its words cancel out and
        only the section headings decide (the pre-R-2 behaviour, unchanged);
        sections of DIFFERENT documents are told apart by their titles (R-2).
        """
        return HEADING_SEP.join(p for p in (self.document_title, self.heading) if p)

    @property
    def terms(self) -> frozenset[str]:
        return frozenset(tokens(self.branch_heading))


def _int(raw: Any) -> int | None:
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def group(hits: Sequence[dict[str, Any]]) -> list[Section] | None:
    """Labelled sections of the pool, best score first.

    ``None`` means "never branch": a hit without a ``section_id`` cannot be
    offered as a choice nor narrowed by, and acting on only SOME of the evidence
    would hide a case. A section with an empty ``section_path`` is a candidate
    only when it is the ONLY section of its document in the pool and the document
    has a title — a flat document's single block, whose label is its title (R-2).
    A structured document's preamble stays evidence but is never a "case".
    """
    acc: dict[int, Section] = {}
    for hit in hits or ():
        section_id = _int(hit.get("section_id"))
        if section_id is None:
            return None
        try:
            chunk_id = int(hit.get("chunk_id") or 0)
            score = float(hit.get("score") or 0.0)
        except (TypeError, ValueError):
            return None
        text = str(hit.get("text") or "")
        found = acc.get(section_id)
        if found is None:
            acc[section_id] = Section(
                section_id, _int(hit.get("document_id")), score,
                str(hit.get("section_path") or "").strip(),
                str(hit.get("title") or "").strip(), text, chunk_id, _first_line(text))
            continue
        found.text = f"{found.text}\n{text}"
        found.score = max(found.score, score)
        if chunk_id and chunk_id < found.first_chunk_id:
            found.first_chunk_id, found.first_line = chunk_id, _first_line(text)
    per_doc: dict[int | None, int] = {}
    for section in acc.values():
        per_doc[section.document_id] = per_doc.get(section.document_id, 0) + 1
    kept = [
        s for s in acc.values()
        if s.path or (s.document_title and s.document_id is not None
                      and per_doc[s.document_id] == 1)
    ]
    return sorted(kept, key=lambda s: (-s.score, s.section_id))


def same_text(a: Section, b: Section) -> bool:
    """Identical content cannot produce two different answers (condition 4)."""
    return " ".join(scope_mod.fold(a.text).split()) == " ".join(scope_mod.fold(b.text).split())


@dataclass(frozen=True)
class Branches:
    """The top section and its rivals — the competing cases of one turn."""

    top: Section
    rivals: tuple[Section, ...]

    @property
    def candidates(self) -> tuple[Section, ...]:
        return (self.top, *self.rivals)

    def distinct(self, section: Section) -> frozenset[str]:
        """``section``'s distinguishing terms: its heading words NOT shared by
        every candidate (structure words and numbers never count)."""
        shared = frozenset.intersection(*(c.terms for c in self.candidates))
        return section.terms - shared


def branches(
    hits: Sequence[dict[str, Any]], *, question: str,
    score_ratio: float | None = SCORE_RATIO,
    covers: Covers = covers_topic, row: IsRow = is_row,
) -> Branches | None:
    """The competing cases in ``hits``, or ``None`` when there is no ambiguity.

    The R-31 conditions of :mod:`kb_clarify` (its module docstring is the full
    rationale): labelled sections, the top is not a spreadsheet row and is ON
    THE QUESTION'S TOPIC, and a rival is not a row, says something different, is
    on the topic, and its branch heading differs from the top's in BOTH
    directions. ``score_ratio=None`` drops condition 3 (used to find a NAMED
    branch). ``covers`` / ``row`` are injectable so :mod:`kb_clarify`'s own seam
    (tests neutralise its gates by monkeypatching its module names) stays live.
    """
    sections = group(hits)
    if sections is None or len(sections) < MIN_SECTIONS:
        return None
    top = sections[0]
    if top.score <= 0 or row(top.heading):
        return None  # R-2: the BEST evidence is a grid row — not a choice of cases
    pool = [top]
    for section in sections[1:]:
        if row(section.heading):
            continue
        if score_ratio is not None and section.score < score_ratio * top.score:
            continue
        if same_text(section, top):
            continue
        if not (top.terms - section.terms) or not (section.terms - top.terms):
            continue
        pool.append(section)
    terms = topic_terms(question)
    if not covers(top.text, _topic_for(top, pool, terms)):
        return None  # R-1 — including "no topic words at all"
    rivals = [s for s in pool[1:] if covers(s.text, _topic_for(s, pool, terms))]
    return Branches(top, tuple(rivals)) if rivals else None


def competing(found: Branches, *, question: str) -> tuple[Branches | None, dict[str, int]]:
    """The candidates that are really competing CASES of the question (#2839), for
    the ask-back only — :func:`narrow_named` never calls it. Both rules only NARROW:

    * C8 — across documents a case is a document, so its TITLE must carry a topic
      word of the question (:func:`shared_words`, marks-aware: "nghỉ" ≠ "nghị"). A
      dossier/deadline policy whose body merely cross-references the topic is not
      a case of it. Within one document the title is shared, so C8 does not apply;
      when NO title carries a topic word there is no anchor to compare against, so
      C8 drops nothing (gate only on evidence — never on doubt).
    * C9 — a candidate whose question-topic words (:func:`passage_words`) are a
      STRICT subset of another section's OF THE SAME DOCUMENT is the same case
      with less evidence, not a rival: it lacks the very specifier ("Khối Orion",
      "thử việc") that picks it. Across documents a missing word may be incidental
      ("tháng" in a per-day rate), which is doubt, not evidence — those keep
      asking, as do equal or incomparable coverages.

    Returns the kept branches (``None`` when fewer than two remain) and how many
    candidates each rule dropped (``{"title": n, "subset": m}``) for the metric.
    """
    terms = topic_terms(question)
    cases = list(found.candidates)
    dropped = {"title": 0, "subset": 0}
    if len({c.document_id for c in cases}) > 1:
        kept = [c for c in cases if shared_words(question, c.document_title) & terms]
        if kept:  # no title anchors the topic ⇒ no evidence either way: keep all
            dropped["title"], cases = len(cases) - len(kept), kept
    cover = {c.section_id: terms & passage_words(c.text, c.path, c.document_title)
             for c in cases}
    kept = [c for c in cases
            if not any(o.document_id == c.document_id
                       and cover[c.section_id] < cover[o.section_id] for o in cases)]
    dropped["subset"], cases = len(cases) - len(kept), kept
    return (Branches(cases[0], tuple(cases[1:])) if len(cases) >= MIN_SECTIONS
            else None), dropped


def _topic_for(
    section: Section, pool: Sequence[Section], terms: frozenset[str],
) -> frozenset[str]:
    """The question's topic words that ``section`` must cover (R-1 condition 6).

    Words that NAME another candidate's case (they appear in its branch heading
    but not in this section's) are set aside: "nhân viên bán thuốc được thưởng
    FriendSell thế nào" asks about FriendSell; "nhân viên bán thuốc" is the
    BRANCH. Without this the TVDVKH section can never be a candidate for that
    question, so the pool is never narrowed and the composer answers from it —
    the CI 2026-10-29 incident. A question of only branch words leaves nothing to
    cover, and :func:`covers_topic` of nothing is ``False`` (fail toward "no").
    """
    own = set(words(section.branch_heading))
    others: set[str] = set()
    for other in pool:
        if other.section_id != section.section_id:
            others.update(words(other.branch_heading))
    return terms - (others - own)


@dataclass(frozen=True)
class Branch:
    """The branch(es) a question names, and the terms of the ones it does not.

    ``documents`` / ``rival_documents``: the documents of the named and of the
    competing cases. A document that is ONLY a rival's is dropped whole when
    narrowing, and one that is only the named case's is kept whole (Rev 3, N6): a
    case that IS a document speaks about that case in every section, so its
    "Điều kiện" belongs to it even when another case's "Điều kiện" heading made the
    word "kiện" look like a rival's term."""

    section_ids: frozenset[int]
    competing: frozenset[str]
    documents: frozenset[int] = frozenset()
    rival_documents: frozenset[int] = frozenset()


def named_branch(found: Branches | None, *, question: str) -> Branch | None:
    """Which candidate(s) the question names: those whose distinguishing terms
    share the MOST words with the question. ``None`` when it names none (the
    turn may then need to ask back)."""
    if found is None:
        return None
    asked = tokens(question)
    score = {c.section_id: len(_naming_words(found, c, asked, question)) for c in found.candidates}
    best = max(score.values())
    if best <= 0:
        return None
    # The case(s) named by the MOST question words: "nhân viên bán thuốc được thưởng"
    # names the NVBT case by 4 words, the TVDVKH one only by "thưởng" (shared by
    # the two documents, absent from a third candidate's heading).
    named = [c for c in found.candidates if score[c.section_id] == best]
    own = frozenset().union(*(found.distinct(c) for c in named))
    ids = {c.section_id for c in named}
    others = [c for c in found.candidates if c.section_id not in ids]
    competing = frozenset().union(*(found.distinct(c) for c in others)) - own
    docs = frozenset(c.document_id for c in named if c.document_id is not None)
    rivals = frozenset(c.document_id for c in others if c.document_id is not None)
    return Branch(frozenset(ids), competing, docs - rivals, rivals - docs)


def _naming_words(found: Branches, case: Section, asked: Collection[str],
                  question: str) -> set[str]:
    """Question words that NAME ``case``: its distinguishing heading terms that no
    competing case talks about. A word another case's TEXT also uses is the
    topic, not the case — "thưởng FriendSell tính thế nào" must not narrow to the
    one document whose TITLE happens to say "thưởng" while the other document's
    body says it too (review Pass 2, false narrowing). Marks count when typed
    (:func:`shared_words`: "nhận" never names "Nhân viên …"). Fails toward "names
    nothing", i.e. toward the ask-back, never toward hiding a case."""
    named = found.distinct(case) & set(asked) & shared_words(question, case.branch_heading)
    for other in found.candidates:
        if other.section_id != case.section_id:
            named -= set(words(other.text)) - other.terms
    return named


def _hit_terms(hit: dict[str, Any]) -> frozenset[str]:
    path = str(hit.get("section_path") or "").strip()
    heading = heading_of(path, _first_line(str(hit.get("text") or "")))
    title = str(hit.get("title") or "").strip()
    return frozenset(tokens(HEADING_SEP.join(p for p in (title, heading) if p)))


def narrow(pool: Iterable[dict[str, Any]], branch: Branch) -> list[dict[str, Any]]:
    """Hits of ``branch`` plus NEUTRAL hits, in the pool's own order.

    Neutral = a hit whose branch heading carries none of the competing branches'
    distinguishing terms (a shared general rule). Across documents the case is the
    document: every hit of a named-only document stays, every hit of a rival-only
    document goes (:class:`Branch`). Never widens: it only removes hits.
    """
    out: list[dict[str, Any]] = []
    for hit in pool or ():
        doc = _int(hit.get("document_id"))
        if _int(hit.get("section_id")) in branch.section_ids or doc in branch.documents:
            out.append(hit)
        elif doc not in branch.rival_documents and not _hit_terms(hit) & branch.competing:
            out.append(hit)
    return out


def narrow_named(
    hits: Sequence[dict[str, Any]], *, question: str,
    covers: Covers = covers_topic, row: IsRow = is_row,
) -> list[dict[str, Any]] | None:
    """R-1 — the evidence narrowed to the branch the question names, or ``None``
    when the question names no branch (the pool is then used as is)."""
    found = branches(hits, question=question, score_ratio=None, covers=covers, row=row)
    branch = named_branch(found, question=question)
    return None if branch is None else narrow(hits, branch)


def option_cases(found: Branches, *, cap: int) -> list[Section]:
    """The cases offered as buttons: ONE per document when they span documents.

    Across documents a case IS a document (the title distinguishes it, R-2), so two
    sections of the same document ("Mức phụ cấp" and "Đối tượng áp dụng") are one
    choice, not two — the kind E2E 2026-10-29 offered document B2 twice (TD-2272).
    Within one document the sections are the cases (the pre-R-2 rule, unchanged).
    Best-scored first; at most ``cap``.
    """
    cases = list(found.candidates)
    if len({c.document_id for c in cases}) > 1:
        seen: set[int | None] = set()
        cases = [c for c in cases
                 if not (c.document_id in seen or seen.add(c.document_id))]
    return cases[:cap]


#: Separators between the parts of a document TITLE ("Thưởng giới thiệu ứng viên -
#: Nhân viên bán hàng", "Phụ cấp ca gãy (Nhân viên kho)"). A part shared by every
#: case is the subject; the part that differs is the case, kept INTACT.
_TITLE_PARTS = re.compile(r"\s+[-–—:|›]\s+|[()\[\]]")


def _title_parts(title: str) -> list[str]:
    return [p.strip() for p in _TITLE_PARTS.split(title or "") if p and p.strip()]


def _trim_common_run(raws: Sequence[list[str]]) -> list[list[str]]:
    """Drop the word run every list STARTS with and the one every list ENDS with
    (compared folded), keeping each remainder verbatim and in order."""
    folded = [[scope_mod.fold(w) for w in r] for r in raws]
    shortest = min(len(f) for f in folded)
    head = 0
    while head < shortest and len({f[head] for f in folded}) == 1:
        head += 1
    tail = 0
    while (tail < shortest - head
           and len({f[len(f) - 1 - tail] for f in folded}) == 1):
        tail += 1
    return [r[head:len(r) - tail] for r in raws]


def _title_labels(chosen: Sequence[Section]) -> list[str]:
    """What tells the documents' titles apart, as INTACT phrases (TD-2272).

    Title parts shared by every case are dropped whole ("Thưởng giới thiệu ứng
    viên"), so the role phrase survives as written ("Nhân viên bán hàng", "Kỹ thuật
    viên") — dropping shared WORDS instead cut "viên" (shared via "ứng viên") out of
    both. Without a shared part, the common leading/trailing word run is trimmed
    ("Thưởng FriendSell" → "nhân viên bán thuốc"). ``""`` for a case nothing
    distinguishes; the caller then falls back.
    """
    parts = [_title_parts(c.document_title) for c in chosen]
    shared = set.intersection(*({scope_mod.fold(p) for p in ps} for ps in parts))
    kept = [[p for p in ps if scope_mod.fold(p) not in shared] for ps in parts]
    if shared and all(kept):
        return [" ".join(k)[:LABEL_CHARS] for k in kept]
    runs = _trim_common_run([c.document_title.split() for c in chosen])
    return [" ".join(w.strip(TRIM_EDGE) for w in r).strip(TRIM_EDGE)[:LABEL_CHARS]
            for r in runs]


#: Edge punctuation of a trimmed title run ("- Kỹ thuật viên" → "Kỹ thuật viên").
TRIM_EDGE = " -–—:|›,;()[]"


def option_labels(chosen: Sequence[Section]) -> list[str]:
    """R-3 button texts for ``chosen`` (one per case, same order), never two alike.

    One document ⇒ each section heading minus what the headings share (pre-R-2).
    Several documents ⇒ the distinguishing part of the TITLE, intact
    (:func:`_title_labels`) — the section heading ("Mức", "Đối tượng áp dụng") is not
    what the employee chooses between. A label that comes out empty or equal to
    another falls back to the word-wise branch-heading rule, then to the heading.
    """
    if len({c.document_title for c in chosen}) <= 1:
        shared: set[str] = set.intersection(*(set(tokens(c.heading)) for c in chosen))
        labels = [distinguishing_label(c.heading, shared) for c in chosen]
    else:
        labels = _title_labels(chosen)
        common = set.intersection(*(set(words(c.branch_heading)) for c in chosen))
        folded = [scope_mod.fold(lab) for lab in labels]
        labels = [
            lab if lab and folded.count(scope_mod.fold(lab)) == 1
            else distinguishing_label(c.branch_heading, common)
            for lab, c in zip(labels, chosen)
        ]
    return [lab or c.heading or c.document_title for lab, c in zip(labels, chosen)]


def evidence_document_ids(
    hits: Sequence[dict[str, Any]], *, question: str,
) -> list[int]:
    """R-4 — the documents that are the BASIS of this turn's answer.

    A document counts when its passages in ``hits`` (title included) are ON THE
    QUESTION'S TOPIC (:func:`covers_topic`). Fail-closed: when no document can be
    shown to be on topic (no topic words, or none covers them) EVERY document of
    the pool counts, so the conflict gate blocks exactly as before.
    """
    texts: dict[int, list[str]] = {}
    for hit in hits or ():
        doc = _int(hit.get("document_id"))
        if doc is None:
            continue
        texts.setdefault(doc, [str(hit.get("title") or "")]).append(
            str(hit.get("text") or ""))
    terms = topic_terms(question)
    on_topic = [d for d, parts in texts.items() if covers_topic("\n".join(parts), terms)]
    return on_topic or list(texts)


__all__ = [
    "HEADING_SEP", "MIN_SECTIONS", "SCORE_RATIO",
    "Branch", "Branches", "Section", "branches", "competing", "evidence_document_ids", "group",
    "heading_of", "named_branch", "narrow", "narrow_named", "option_cases", "option_labels",
    "same_text",
]
