"""What a dialog check recognises in one reply — the pure rules behind
:mod:`.kb_golden_dialog`.

Split out when the frame gate and the ``salutation`` artefact class pushed
``kb_golden_dialog.py`` past its 500-LOC budget (§6.2); **no behaviour change**. The
division is the same one :mod:`services.runtime.knowledge.faq_clean_rules` makes:
pattern data and side-effect-free classifiers here, orchestration (frame/body split,
per-conversation scoring, aggregation, gate) there. ``kb_golden_dialog`` re-exports
every public name, so ``dlg.frame_kind`` / ``dlg.paragraphs`` / ``dlg.is_procedural``
keep working for the scorer, the report and the tests.

Every function here is a pure function of a string: no model, no clock, no network,
no persona state. The one rule that is NOT re-implemented is the greeting — it is
borrowed from the publish-time stripper (see :func:`salutation_artefact`) so a single
definition serves both the cleaner and the gate that measures it.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from . import kb_golden_text as gt

#: A frame line is short. Above this a ``:``-terminated line is prose, and prose
#: that introduces the answer is part of the answer.
MAX_FRAME_WORDS = 20

_CITATION_MARKER = re.compile(r"\[c:", re.IGNORECASE)
_DIGIT = re.compile(r"\d")
_BULLET = re.compile(r"^[\s\-–—•*·>]+")

#: Labels a Q&A workbook puts in front of its answer cell. Diacritic-folded and
#: matched only at the very start of the body, optionally behind a bullet, so
#: "trả lời" *inside* a sentence is untouched.
ARTEFACT_LABELS: tuple[str, ...] = (
    "tra loi", "cau tra loi", "dap an", "noi dung tra loi", "a", "q", "cau hoi",
)
_LABEL_RE = re.compile(
    r"^(?:" + "|".join(re.escape(label) for label in ARTEFACT_LABELS) + r")\s*:",
    re.IGNORECASE)

#: Phrases that make a ``:``-terminated line talk about *answering* instead of
#: about the subject — the published-FAQ "double lead-in" (G3). Data, in the same
#: spirit as ``kb_tone.BANNED_PHRASES``: folded, whole-phrase, extendable without
#: touching the logic.
LEAD_IN_MARKERS: tuple[str, ...] = (
    "xin tra loi", "xin phep tra loi", "tra loi anh chi", "tra loi nhu sau",
    "xin giai dap", "giai dap nhu sau", "noi dung nhu sau", "thong tin nhu sau",
    "cau tra loi la", "cau tra loi nhu sau",
)

#: Markers that make a question a **procedure** question ("how do I …", "where
#: do I …"). Used by :func:`is_procedural` to decide that an empathy opener is
#: misplaced (G2). A lexical rule over the question text — never a list of
#: specific questions, so it generalises to questions nobody has asked yet.
PROCEDURAL_MARKERS: tuple[str, ...] = (
    "lam sao", "lam the nao", "the nao de", "cach nao", "cach de", "cach thuc",
    "thu tuc", "quy trinh", "huong dan", "o dau", "dau de", "can lam gi",
    "phai lam gi", "tao don", "nop don", "gui don", "dang ky", "khai bao",
    "nop ho so", "lam don", "xin nghi the nao",
)


def fold(text: str) -> str:
    """Eval-side canonical fold (same helper the scorer uses for titles)."""
    return gt.strip_diacritics(text or "").lower().strip()


def paragraphs(reply: str) -> list[str]:
    """Blank-line-separated blocks of ``reply``, stripped, empties dropped.

    The persona joins opener / body / closer with a blank line
    (``kb_persona.faq_reply``), so a paragraph is the unit a frame line occupies.
    """
    return [block.strip() for block in re.split(r"\n\s*\n", reply or "")
            if block.strip()]


def word_count(text: str) -> int:
    return len([token for token in (text or "").split() if token.strip("-–—•*·")])


def states_fact(line: str) -> bool:
    """Does ``line`` carry a figure or a citation marker (i.e. say something)?"""
    return bool(_DIGIT.search(line or "") or _CITATION_MARKER.search(line or ""))


def frame_kind(line: str, *, frame_lines: Iterable[str], has_body: bool) -> str:
    """``"curated"``, ``"heuristic"`` or ``""`` for one candidate frame line.

    ``curated`` — the exact line the persona owns (closed set).
    ``heuristic`` — short, ends with ``:``, states no fact, and something follows
    it. That is the shape of every canned opener, including one added tomorrow.
    """
    candidate = (line or "").strip()
    if not candidate:
        return ""
    if candidate in set(frame_lines):
        return "curated"
    if not has_body or not candidate.endswith(":"):
        return ""
    if states_fact(candidate) or word_count(candidate) > MAX_FRAME_WORDS:
        return ""
    return "heuristic"


def is_procedural(question: str) -> bool:
    """Is ``question`` about *how to do* something (vs. a sensitive life event)?

    The default hook for the misplaced-empathy check. Lexical and folded, so it
    survives diacritic-free typing; replaceable per call site, which is why the
    check takes it as an argument instead of reading it from here.
    """
    folded = fold(question)
    return any(marker in folded for marker in PROCEDURAL_MARKERS)


def label_artefact(line: str) -> bool:
    """Does ``line`` open with a Q&A-workbook answer label (``TRẢ LỜI:``)?"""
    return bool(_LABEL_RE.match(fold(_BULLET.sub("", line or ""))))


def salutation_artefact(line: str) -> bool:
    """Does ``line`` open with a greeting aimed at the reader?

    Reuses :func:`faq_clean_rules.salutation_span` — the publish-time stripper's own
    rule — so "this is a greeting, not an answer" has ONE definition (§6.4) and the
    gate cannot drift from the cleaner meant to satisfy it. A greeting reaching no
    addressee ("Chào mừng ngày 8/3…") is content and not flagged. Degrades to
    ``False`` if the knowledge package is unavailable: a missing rule must not crash
    a run, and ``artefact_labels`` losing a leg is visible in the numbers.
    """
    try:
        from services.runtime.knowledge.faq_clean_rules import salutation_span
    except ImportError:  # pragma: no cover - exercised by the fallback test
        return False
    return salutation_span(line or "") > 0


def lead_in_kind(line: str) -> str:
    """``"meta"``, ``"generic"`` or ``""`` for a body-opening ``:``-line.

    ``meta`` — the line talks about answering (:data:`LEAD_IN_MARKERS`): pure
    noise in front of the answer, counted as an artefact.
    ``generic`` — any other short fact-free ``:``-line: usually a legitimate list
    lead-in, so it is observed only.
    """
    candidate = (line or "").strip()
    if not candidate.endswith(":") or states_fact(candidate):
        return ""
    folded = fold(_BULLET.sub("", candidate))
    if any(marker in folded for marker in LEAD_IN_MARKERS):
        return "meta"
    return "generic" if word_count(candidate) <= MAX_FRAME_WORDS else ""


#: How many leading blocks :func:`scan_head` may walk: a frame-shaped line, a list
#: lead-in, and stacked debris (the live workbook put a label and a greeting on one
#: line, never deeper). A loop over untrusted text always gets a bound.
MAX_HEAD_BLOCKS = 4


@dataclass(frozen=True)
class HeadScan:
    """Workbook debris found at the head of an answer, counted per class."""

    line: str = ""
    labels: int = 0
    salutations: int = 0
    lead_in_meta: int = 0
    lead_in_generic: int = 0

    @property
    def artefacts(self) -> int:
        """What the ``artefact_labels`` gate counts — a legitimate list lead-in
        (``lead_in_generic``) is content and deliberately excluded."""
        return self.labels + self.salutations + self.lead_in_meta


def scan_head(blocks: Sequence[str]) -> HeadScan:
    """Walk the leading lines of an answer and count the debris in front of it.

    A WALK, not "the one line after the opener" — which is what this used to be,
    and why ``lead_in_meta`` read 0 on a run that had two of them:

    * a reply with no opener at all still has a first line, and "Dạ, Tím xin trả
      lời anh chị về … ạ:" is debris wherever it sits;
    * a HEURISTIC frame is only a guess, so letting it consume line 1 lets a guess
      hide a known artefact (one live meta lead-in was short enough to look like a
      frame, so it was never scanned);
    * a legitimate list lead-in ("… theo các cách sau:") is neither debris nor a
      fact, so the walk steps OVER it rather than stopping and going blind to the
      ``TRẢ LỜI:`` sitting behind it.

    The walk stops at the first line that states something — that line is the
    answer, and anything after it is not "head" debris. ``line`` is the first
    flagged line, kept as the report's evidence.
    """
    line = ""
    labels = salutations = meta = generic = 0
    for block in list(blocks)[:MAX_HEAD_BLOCKS]:
        candidate = (block.splitlines() or [""])[0]
        hit_label = label_artefact(candidate)
        hit_salutation = salutation_artefact(candidate)
        kind = lead_in_kind(candidate)
        if not (hit_label or hit_salutation or kind):
            break
        if not line and (hit_label or hit_salutation or kind == "meta"):
            line = candidate.strip()
        labels += int(hit_label)
        salutations += int(hit_salutation)
        meta += int(kind == "meta")
        generic = max(generic, int(kind == "generic"))
    return HeadScan(line=line, labels=labels, salutations=salutations,
                    lead_in_meta=meta, lead_in_generic=generic)


__all__ = [
    "ARTEFACT_LABELS", "HeadScan", "LEAD_IN_MARKERS", "MAX_FRAME_WORDS",
    "MAX_HEAD_BLOCKS", "PROCEDURAL_MARKERS", "fold", "frame_kind", "is_procedural",
    "label_artefact", "lead_in_kind", "paragraphs", "salutation_artefact",
    "scan_head", "states_fact", "word_count",
]
