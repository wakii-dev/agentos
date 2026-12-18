"""The verifier's TEXT grammar: citation markers + line/sentence segmentation.

Split out of :mod:`kb_answer_verify` (500-LOC budget) when spec ``kb-learning-loop``
R-10 added two readers of the same grammar — the lead-in rule
(:mod:`kb_verify_leadin`) and the table-cell reading (:mod:`kb_verify_table`). One
definition, re-exported by :mod:`kb_answer_verify` under the names every consumer
already imports; this module imports nothing from the verifier, so there is no cycle.
Moved verbatim — no pattern changed.
"""
from __future__ import annotations

import re

#: ``[c:812]`` — the prompt contract's citation syntax. Drifting whitespace AND a
#: comma-separated id list (``[c:1481, 1480]``) are tolerated: normalisation, not
#: relaxation — the ids get PARSED (checked against this turn's hits) and the marker
#: RECOGNISED, so :func:`strip_markers` drops it before claim extraction (else its
#: chunk ids are read as policy figures — 2 of 6 golden fails). #2982: the prefix may
#: repeat inside the bracket (``[c:2455, c:2396]``) — same normalisation, same reason.
CITATION_RE = re.compile(r"\[\s*c\s*:\s*(\d+(?:\s*,\s*(?:c\s*:\s*)?\d+)*)\s*\]")
_MARKER_ID_RE = re.compile(r"\d+")


def parse_markers(text: str) -> list[int]:
    """Cited ids, first-appearance order, de-duplicated (one marker may name several)."""
    out: list[int] = []
    for raw in CITATION_RE.findall(text or ""):
        for part in _MARKER_ID_RE.findall(raw):
            value = int(part)
            if value not in out:
                out.append(value)
    return out


def strip_markers(text: str) -> str:
    """Remove the markers from the text shown to the user.

    Citations travel as structured ``done.data.citations[]``, so the prose stays
    clean. Spacing left by a removed marker is collapsed, and a space before
    sentence punctuation is repaired.
    """
    stripped = CITATION_RE.sub("", text or "")
    stripped = re.sub(r"[ \t]{2,}", " ", stripped)
    stripped = re.sub(r"[ \t]+([.,;:!?)\]])", r"\1", stripped)
    stripped = re.sub(r"[ \t]+\n", "\n", stripped)
    return stripped.strip()


#: Split a line into sentences at a terminal . ! ? followed by whitespace. A
#: grouped number ("1.500.000") has NO space after its inner dots, so it is never
#: split there; a decimal mid-number is likewise safe.
#: Not after a one-letter abbreviation ("liên hệ P. Nhân sự", "TP. HCM" is 2+).
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])(?<![\s(][A-ZĐ]\.)\s+")
#: Paragraph/line boundaries — the persona opener and closer arrive as their own
#: lines (``kb_persona.faq_reply`` joins parts with a blank line).
LINE_SPLIT_RE = re.compile(r"\n+")
#: A fragment is a CONTENT sentence (must be cited) only when it has a real word —
#: an alphabetic run of ≥2 letters. A bare number, a lone ``[c:id]`` marker, a
#: bullet dash or punctuation is not a standalone claim needing its own citation.
HAS_WORDS_RE = re.compile(r"[^\W\d_]{2,}", re.UNICODE)


def split_sentences(text: str) -> list[str]:
    """Sentences of ``text`` (terminal .!? + space; grouped numbers never split).

    Shared with the mock composer double so it cites exactly what the verifier
    now requires (DRY)."""
    return [s for s in SENTENCE_SPLIT_RE.split(text or "") if s.strip()]


def content_lines(text: str) -> list[str]:
    """The non-blank lines of ``text`` — the verifier's line index space."""
    return [ln for ln in LINE_SPLIT_RE.split(text or "") if ln.strip()]


__all__ = [
    "CITATION_RE", "HAS_WORDS_RE", "LINE_SPLIT_RE", "SENTENCE_SPLIT_RE",
    "content_lines", "parse_markers", "split_sentences", "strip_markers",
]
