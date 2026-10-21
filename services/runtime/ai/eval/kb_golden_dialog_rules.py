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
no persona state. Three rules are NOT re-implemented here: the greeting is borrowed
from the publish-time stripper (see :func:`salutation_artefact`), and — since R-10 —
"what an opener looks like" (:func:`frame_kind` and the helpers it needs) and "did
the model announce the answer instead of giving it"
(:func:`~services.runtime.ai.kb_display.meta_lead_in`, see :func:`lead_in_kind`) are
imported from :mod:`services.runtime.ai.kb_display`, the production stage that
REMOVES such a line. A gate measuring openers with its own copy of the rule the fix
uses would stop measuring the fix the first time either side moved (§6.4).
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from services.runtime.ai.kb_display import (
    BULLET as _BULLET,
    MAX_FRAME_WORDS,
    blocks as paragraphs,
    frame_kind,
    meta_lead_in,
    states_fact,
    word_count,
)

from . import kb_golden_text as gt

#: Labels a Q&A workbook puts in front of its answer cell. Diacritic-folded and
#: matched only at the very start of the body, optionally behind a bullet, so
#: "trả lời" *inside* a sentence is untouched.
ARTEFACT_LABELS: tuple[str, ...] = (
    "tra loi", "cau tra loi", "dap an", "noi dung tra loi", "a", "q", "cau hoi",
)
_LABEL_RE = re.compile(
    r"^(?:" + "|".join(re.escape(label) for label in ARTEFACT_LABELS) + r")\s*:",
    re.IGNORECASE)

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


#: Answer tiers whose BODY is curated text served VERBATIM: a published FAQ
#: (``T1_faq``) is the workbook's own answer cell, and R-32 forbids editing it at
#: serve time. The voice there is a property of the SOURCE CONTENT — to be linted
#: when the FAQ is approved (``faq_clean.observe_tone``) — not of the dialog, which
#: is why :func:`kb_golden_score.score_turn` has always scored the opener/closer
#: frame of such a reply and not its body. ONE vocabulary, read by BOTH
#: measurements (OQ-21, B 2026-10-20): before this, the same ``scores.json`` held a
#: per-turn ``tone_findings: []`` and a dialog ``body_voice_hard: 1`` for the very
#: same reply.
#:
#: Data, not a branch: the string is the production tier label
#: (``kb_answer_frames.TIER_FAQ``), copied here rather than imported because the
#: eval must stay importable without the answer package (the same reason
#: :class:`kb_golden_dialog.PersonaVoice` is a seam). A new verbatim tier needs one
#: entry here and no change to the gate.
CURATED_BODY_TIERS: frozenset[str] = frozenset({"T1_faq"})


def body_lint(issues: Sequence[str],
              tier: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Body tone findings split into ``(gated, waived because curated)``.

    A waived finding is RETURNED, never dropped: the dialog row publishes its count
    (``body_voice_curated``), so "the gate stopped counting this" stays visible in
    the evidence and the publish-time lint backlog keeps a number.
    """
    if str(tier or "") in CURATED_BODY_TIERS:
        return (), tuple(issues)
    return tuple(issues), ()


def repeat_counts(lines: Sequence[str]) -> tuple[int, int]:
    """``(replies sharing a line with another, back-to-back pairs)``.

    Order matters for the second number: ``back_to_back`` counts *adjacent*
    answered replies with the identical line, which is the lived defect ("it just
    said that"). Empty lines (no frame used) never count as a repeat.
    """
    present = [line for line in lines if line]
    counts: dict[str, int] = {}
    for line in present:
        counts[line] = counts.get(line, 0) + 1
    repeated = sum(1 for line in present if counts[line] > 1)
    back_to_back = sum(1 for before, after in zip(lines, lines[1:])
                       if before and before == after)
    return repeated, back_to_back


def fold(text: str) -> str:
    """Eval-side canonical fold (same helper the scorer uses for titles)."""
    return gt.strip_diacritics(text or "").lower().strip()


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

    ``meta`` — the line ANNOUNCES the answer instead of giving it: pure noise in
    front of the answer, counted as an artefact. The rule is
    :func:`kb_display.meta_lead_in`, imported from the production stage that
    REMOVES such a line, for the same reason :func:`frame_kind` is (§6.4): this
    gate used to carry its own list of ten contiguous phrases, so
    "… xin gửi anh chị thông tin như sau ạ:" counted while
    "… xin gửi anh chị thông tin **về một số định mức** … như sau ạ:" — the same
    act, the same reply, one modifier longer — did not, and a reworded lead-in
    read as "gate passed" (TD-0574).
    ``generic`` — any other short fact-free ``:``-line: usually a legitimate list
    lead-in, so it is observed only.
    """
    candidate = (line or "").strip()
    if not candidate.endswith(":") or states_fact(candidate):
        return ""
    if meta_lead_in(candidate):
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
    "ARTEFACT_LABELS", "CURATED_BODY_TIERS", "HeadScan", "MAX_FRAME_WORDS",
    "MAX_HEAD_BLOCKS", "PROCEDURAL_MARKERS", "body_lint", "fold", "frame_kind",
    "is_procedural",
    "label_artefact", "lead_in_kind", "meta_lead_in", "paragraphs",
    "repeat_counts",
    "salutation_artefact",
    "scan_head", "states_fact", "word_count",
]
