"""Cell coordinates must never reach the employee — R-3 of ``kb-feedback-wave``.

HR feedback #3: the assistant answered out of a workbook the way the workbook is
addressed — "xem cột A, dòng 2", "Sheet1" — which an employee cannot act on.
:mod:`services.runtime.knowledge.sheet_markdown` fixed the SOURCE (a row is now
named by its key value) and ``knowledge/sheet_relabel`` fixes the labels of
documents already ingested, but neither can fix a passage that was embedded
months ago: its stored text still opens with ``### <sheet> · dòng 12``, so a
grounded answer can legitimately copy that coordinate out of its evidence.

This is the deterministic backstop at the OUTPUT boundary (rules.md §0:
reliability comes from validation, not from asking the model nicely). It runs
after compose, on text the verifier has already accepted, and it **rewrites
rather than refuses**: a coordinate is replaced by the row's own label when the
turn's evidence has one, otherwise the coordinate phrase is dropped. Refusing
would throw away a correct, grounded answer over a wording defect — the wrong
trade for the employee — and "asking the prompt to avoid coordinates" would be a
promise nothing enforces.

Scope is deliberately narrow: ONLY spreadsheet addressing (``dòng <n>``,
``cột <A>``, ``Sheet<n>``). A column NAME is never touched ("cột Mức (VNĐ)" is how
a human refers to the data and is exactly what R-3 asks for), and ``cột`` is only
read as a coordinate when it is followed by a SINGLE letter, which is what an
Excel column is and what no Vietnamese column name is.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Sequence

from . import metrics as _ai_metrics

from services.runtime.knowledge import sheet_markdown

from .kb_citation_compact import section_label
from .kb_display import punct_normalize
from .kb_scope import fold

#: One spreadsheet address, with the preposition that introduces it ("ở dòng 4",
#: "tại cột A") captured separately: the preposition is KEPT when a row label
#: replaces the coordinate ("ghi ở Bảng lương · Bảo vệ ca đêm") and dropped with it
#: when there is nothing to name ("ghi ở của bảng" would be worse than "ghi của
#: bảng"). ``cột`` takes a single letter only — see the module docstring.
#: ``dòng``/``sheet`` take a number, never a name, so "dòng cuối" and "sheet Phụ
#: cấp" are left alone. A chain ("cột A, dòng 2") is ONE match, so it is named once.
_ADDRESS = r"(?:dòng\s*\d{1,6}|cột\s*[A-Za-z]\b|sheet\s*\d{1,3})"
CELL_COORD_RE = re.compile(
    r"(?P<prep>\b(?:ở|tại|trong|theo|xem)\s+)?"
    rf"\b{_ADDRESS}(?:\s*(?:,|và|&)?\s*{_ADDRESS})*",
    re.IGNORECASE,
)

#: Leftovers a removal can create (an emptied bracket, a doubled separator, a
#: space before punctuation, a line that now opens on a comma) are repaired by
#: :func:`kb_display.punct_normalize`, which OWNS that table (R-10, §6.4). It used
#: to live here as ``_TIDY`` and ran only on a turn that happened to contain a
#: coordinate — marker removal and the address rewrite leave exactly the same
#: debris, so the rule moved to the display stage every path goes through and this
#: module calls it. Same rows, same order, plus the two R-10 additions.
#:
#: Leftovers specific to a LABEL or a ``section_path`` ladder are still local: a
#: dangling ladder/row separator ("Bảng phí · " once "dòng 154" is removed, "A › "
#: once the leaf was nothing else). Display-only strings, so trimming the orphaned
#: separator is the whole repair.
_LABEL_TIDY: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\s*[·›|/\-–]\s*$"), ""),
    (re.compile(r"^\s*[·›|/\-–]\s*"), ""),
    (re.compile(r"\s*([·›])\s*(?=[·›])"), ""),
)

#: How often the backstop had to fire, by action — a bounded label set.
#:
#: ``replaced``/``removed`` are the composed-answer scrub (a non-zero ``replaced``
#: means legacy workbook labels are still in the corpus ⇒ run ``sheet_relabel``;
#: ``removed`` means the turn had no row label to name instead). ``label`` is a
#: SECTION LABEL / ``section_path`` that itself carried the coordinate — the R-5
#: defect that let a "fix" write the coordinate straight back — and ``frame`` is a
#: non-reply ``done``-frame field (snippet, ask-back option, scope label) cleaned
#: at the frame boundary. E-11 read 0 samples because only the reply was ever
#: measured; these two actions are what make the other surfaces observable.
CELL_COORDS = _ai_metrics.KB_CELL_COORDS  # declared once in ai/metrics.py (T-3)

#: ``done.data`` fields that reach a human surface and must therefore be
#: coordinate-free (spec R-5 (a)…(f)). Pinned as explicit lists rather than a deep
#: walk of the frame: ``chunk_id``/``document_id``/``section_id``/``verdict`` are
#: machine fields and a blind walk would eventually rewrite one of them.
#:
#: Two groups, because the right repair differs. The **reply** is composed prose
#: that POINTS at a row, so the pointer is NAMED when the evidence identifies one
#: (:func:`scrub`). Everything else is either a LABEL (which *is* the pointer — so
#: there is nothing to name it with) or a VERBATIM window of the passage (where
#: inserting a name would stop it being verbatim), and both simply drop the
#: coordinate (:func:`without_coords`).
_FRAME_NAMED: tuple[str, ...] = ("reply",)
_FRAME_DROPPED_LISTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("citations", ("title", "section_path", "section_label", "snippet")),
    # R-5 (f) / R-7: an ask-back button must never be a cell address. The option
    # keeps its ``section_id`` and ``document_title``, so a label that was ONLY a
    # coordinate degrades to an empty label rather than to a wrong one — building
    # the label coordinate-free in the first place belongs to ``kb_clarify``.
    ("clarify_options", ("label", "document_title")),
    ("scope_options", ("label",)),
)
_FRAME_DROPPED_DICTS: tuple[tuple[str, tuple[str, ...]], ...] = (("scope", ("label",)),)


def has_cell_coords(text: str) -> bool:
    """Does ``text`` address a cell by coordinate (the R-3 output invariant)?"""
    return bool(CELL_COORD_RE.search(text or ""))


def without_coords(text: str) -> str:
    """``text`` with every cell coordinate REMOVED — for a label or a path.

    The no-replacement sibling of :func:`scrub`, and the reason R-5 needs one: a
    section LABEL is itself the pointer, so there is nothing to name it with. A
    legacy workbook leaf ``"Bảng tổng hợp hỏi đáp · dòng 154"`` becomes
    ``"Bảng tổng hợp hỏi đáp"`` (the sheet's own name), and a leaf that was ONLY a
    coordinate becomes ``""`` — empty, never a fabricated name, which is the same
    contract :func:`kb_citation_compact.section_label` already states for a
    section with no heading.

    Pure and idempotent. Also what makes :func:`scrub` safe: the label it
    substitutes goes through here first, so the scrub can no longer put the
    coordinate back (measured 2026-10-16 on the retrieval bench: 3 of 3 main-split
    leaks were exactly that — ``scrub`` replacing ``dòng 154`` with a label whose
    own text ended in ``dòng 154``).
    """
    source = text or ""
    if not CELL_COORD_RE.search(source):
        return source
    out = CELL_COORD_RE.sub("", source)
    out = punct_normalize(out)
    for pattern, repl in _LABEL_TIDY:
        out = pattern.sub(repl, out)
    CELL_COORDS.labels(action="label").inc()
    return out.strip()


def labels_from_hits(hits: Iterable[dict[str, Any]] | None) -> tuple[str, ...]:
    """Row labels of this turn's evidence, best-ranked first, de-duplicated.

    Only SPREADSHEET-ROW sections qualify (``sheet_markdown.is_row_label``): a
    coordinate in an answer can only have come from a grid, so naming it with a
    prose section's heading would assert a provenance that is not there. ``hits``
    arrive in retrieval order, which is why the first label is the best one.

    Every label is passed through :func:`without_coords`, so a legacy label can
    never be handed back as a replacement for the very coordinate it contains.
    """
    out: list[str] = []
    for hit in hits or ():
        path = str(hit.get("section_path") or "")
        if not path or not sheet_markdown.is_row_label(fold(path)):
            continue
        label = without_coords(section_label(path))
        if label and label not in out:
            out.append(label)
    return tuple(out)


def scrub(text: str, labels: Sequence[str] = ()) -> str:
    """``text`` with every cell coordinate replaced by a row label, or dropped.

    The coordinate is NAMED only when the turn's evidence holds EXACTLY ONE
    spreadsheet row: with two or more, picking the best-ranked one would assert a
    provenance nobody proved (the model may have meant the other), so the
    coordinate is removed instead — the answer keeps its figures and loses only a
    pointer the employee could not use anyway.

    Deterministic and idempotent: the output contains no coordinate, so scrubbing
    it again changes nothing — which holds only because every candidate label is
    first passed through :func:`without_coords`. Before R-5 it did NOT hold: a
    legacy leaf such as ``"Bảng tổng hợp hỏi đáp · dòng 154"`` was substituted for
    the coordinate it contained, so the "scrubbed" answer still showed ``dòng
    154``. **Prefix-stable**, which is what lets the streaming composer scrub each
    verified prefix as it ships: every form this matches lives inside one sentence
    (no match can contain a sentence-terminal ``.``/``!``/``?`` followed by a
    space), and the composer only ever cuts a prefix at a sentence boundary — so
    scrubbing a prefix yields exactly the prefix of the full scrub.
    """
    source = text or ""
    if not CELL_COORD_RE.search(source):
        return source
    usable = [clean for clean in (without_coords(str(label).strip())
                                  for label in labels or ()) if clean]
    label = usable[0] if len(usable) == 1 else ""
    scrubbed = CELL_COORD_RE.sub(
        lambda m: f"{m.group('prep') or ''}{label}" if label else "", source)
    if label:
        # "cột A, dòng 2 trong Sheet1" is two matches (the preposition starts the
        # second), so the same label can land twice in a row — one pointer, once.
        quoted = re.escape(label)
        scrubbed = re.sub(
            rf"{quoted}(?:\s*(?:,|và|&)?\s*(?:ở|tại|trong|theo|xem)?\s*{quoted})+",
            label, scrubbed)
    scrubbed = punct_normalize(scrubbed).strip()
    CELL_COORDS.labels(action="replaced" if label else "removed").inc()
    return scrubbed


def scrub_frame(data: dict[str, Any] | None, labels: Sequence[str] = ()) -> None:
    """Clean every HUMAN-FACING string of one ``done.data`` frame, IN PLACE.

    The frame boundary R-5 asks for: the reply was already scrubbed by the
    composer, but the citation label, the excerpt, the ask-back buttons and the
    scope labels are assembled elsewhere and were shipped raw — which is how
    "dòng 154" reached the Căn cứ chip, the excerpt, the FAQ source column and the
    stored ``kb_message.citations`` row while the ANSWER looked clean (E-10: four
    surfaces; E-11: the metric read 0 because only the answer was measured).

    Called from the ONE door every tier emits through
    (:func:`kb_answer_frames.emit_done`) and BEFORE the transcript row is written,
    so a reopened conversation, the feedback dialog and the FAQ screens read the
    cleaned value too — a new tier cannot forget it, and the fix does not depend
    on whether the ``sheet_relabel`` backfill has run.

    The reply's pointer is NAMED where the turn's evidence identifies exactly one
    spreadsheet row (:func:`scrub`); labels and verbatim excerpts just lose it.
    The keys touched are pinned in :data:`_FRAME_NAMED` /
    :data:`_FRAME_DROPPED_LISTS` so a machine field (``chunk_id``,
    ``section_id``) can never be rewritten by accident.
    """
    if not isinstance(data, dict):
        return

    def _fix(value: Any, *, name_it: bool) -> Any:
        if not isinstance(value, str) or not CELL_COORD_RE.search(value):
            return value
        CELL_COORDS.labels(action="frame").inc()
        return scrub(value, labels) if name_it else without_coords(value)

    for key in _FRAME_NAMED:
        data[key] = _fix(data.get(key), name_it=True)
    for key, fields in _FRAME_DROPPED_LISTS:
        for row in data.get(key) or ():
            if isinstance(row, dict):
                for name in fields:
                    if name in row:
                        row[name] = _fix(row[name], name_it=False)
    for key, fields in _FRAME_DROPPED_DICTS:
        row = data.get(key)
        if isinstance(row, dict):
            for name in fields:
                if name in row:
                    row[name] = _fix(row[name], name_it=False)


__all__ = ["CELL_COORDS", "CELL_COORD_RE", "has_cell_coords", "labels_from_hits",
           "scrub", "scrub_frame", "without_coords"]
