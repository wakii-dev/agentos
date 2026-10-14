"""Deterministic verifier for a composed KB answer (ADR-0050 §2; spec D-8, R-06).

Reliability must come from validation, not from a prompt that asks nicely
(rules.md §0). Every T2 answer therefore passes four checks, all of them
decidable without a model:

1. **At least one citation marker** ``[c:<chunk_id>]``.
2. **Every cited id is in the retrieved set of THIS turn.** A plausible-looking
   id the model invented, or one left over from an earlier turn, fails.
3. **Every numeric/date claim appears in the cited passages.** Claims are
   extracted with the SAME extractor on both sides
   (:func:`services.runtime.ai.eval.grounding.extract_atomic_claims`) and
   normalised identically, so "1.500.000" in the answer matches "1500000" in the
   source and "15" never matches a source that only says "12".
4. **No redaction sentinel survived.** A leftover «NAME_1» means unredact could
   not restore a masked value — the text is unsafe to show or persist.

A failure is NOT a crash: the caller swaps the whole reply for the standard
refusal and records ``verdict='verify_failed'`` (ADR-0050 §3/§4).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Sequence

from .kb_answer_prompt import NO_ANSWER_TOKEN
from .kb_persona import PERSONA_FRAME_LINES

#: ``[c:812]`` — the prompt contract's citation syntax. Drifting whitespace AND a
#: comma-separated id list (``[c:1481, 1480]``) are tolerated: normalisation, not
#: relaxation — the ids get PARSED (checked against this turn's hits) and the marker
#: RECOGNISED, so :func:`strip_markers` drops it before claim extraction (else its
#: chunk ids are read as policy figures — 2 of 6 golden fails).
CITATION_RE = re.compile(r"\[\s*c\s*:\s*(\d+(?:\s*,\s*\d+)*)\s*\]")

#: Redaction sentinel grammar from :mod:`services.runtime.ai.redactor` («NAME_1»).
#: Checked independently of ``stream_unredact``'s own gate: this one also catches a
#: sentinel that arrived inside a stored chunk rather than from the turn's map.
_SENTINEL_RE = re.compile(r"«[A-Z]+_\d+»")
#: The model sometimes TALKS about a sentinel without its guillemets ("câu hỏi có
#: hai tên bị ẩn (NAME_1, NAME_2)") — that unrestorable mention leaks redaction
#: internals to the employee, so it fails the same check. Categories are the
#: redactor's own (NAME/PHONE/EMAIL/TAXID/CCCD/INV/…): upper-case word + _digits.
_BARE_SENTINEL_RE = re.compile(r"(?<![A-Za-z0-9_])(?:NAME|PHONE|EMAIL|TAXID|CCCD|INV|PHONE_NUMBER|EMAIL_ADDRESS|CREDIT_CARD|BANK|ADDR)_\d+(?![A-Za-z0-9_])")

#: Vietnamese grouped-thousands form (1.500.000) → dotless, so both sides of the
#: comparison normalise to the same token.
_GROUPED_RE = re.compile(r"^\d{1,3}(?:\.\d{3})+$")

REASON_NO_MARKER = "no_citation_marker"
REASON_UNKNOWN_CITATION = "citation_not_retrieved"
REASON_UNGROUNDED_CLAIM = "claim_not_in_cited_chunk"
REASON_LEFTOVER_SENTINEL = "redaction_sentinel_leftover"
#: R-6 / T-5 — a content sentence (a claim-bearing sentence that is NOT a closed
#: persona opener/closer line) carries no ``[c:id]`` marker, so it is unverifiable
#: prose that must not be shown.
REASON_UNCITED_SENTENCE = "uncited_content_sentence"


@dataclass(frozen=True)
class VerifyResult:
    """Outcome of the gate. ``ok`` false ⇒ the answer MUST NOT be shown."""

    ok: bool
    reason: str = ""
    cited_ids: tuple[int, ...] = ()
    detail: tuple[str, ...] = field(default=())


def parse_markers(text: str) -> list[int]:
    """Cited ids, first-appearance order, de-duplicated (one marker may name several)."""
    out: list[int] = []
    for raw in CITATION_RE.findall(text or ""):
        for part in raw.split(","):
            value = int(part.strip())
            if value not in out:
                out.append(value)
    return out


_MD_EMPHASIS_RE = re.compile(r"(\*\*|__)(.+?)\1", re.S)
_MD_HEADING_RE = re.compile(r"^#{1,6}\s+", re.M)


def to_display_text(text: str) -> str:
    """Final reply shown to the user: markers removed and Markdown emphasis /
    headings flattened to plain text (the chat surface renders plain text; a
    leading "- " bullet is kept as-is). Deterministic; applied after verification
    so the verifier still sees exactly what the model wrote."""
    plain = _MD_HEADING_RE.sub("", strip_markers(text))
    return _MD_EMPHASIS_RE.sub(r"\2", plain)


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


# ── streaming preview filter ─────────────────────────────────────────────────

#: Protocol tokens that must never reach the UI preview: the citation markers
#: (they travel structured in ``done.data.citations[]``) and the composer's
#: "no evidence" contract token (the user must see the refusal copy, not a
#: sentinel). The ``done`` frame is authoritative, but the deltas are *rendered*
#: live, so scrubbing has to happen on the wire, not only at the end.
_SUPPRESS_RE = re.compile(f"(?:{CITATION_RE.pattern})|(?:{re.escape(NO_ANSWER_TOKEN)})")

#: Longest suffix the filter may withhold while a protocol token could still be
#: completing across a chunk boundary (``[c:`` … ``]`` arriving in two deltas).
_HOLDBACK_CHARS = max(len(NO_ANSWER_TOKEN), 32)


def _emit_upto(text: str) -> int:
    """Index up to which ``text`` is safe to emit.

    A protocol token is at most :data:`_HOLDBACK_CHARS` long, so only a ``[``
    inside that trailing window can still be completing. Everything from the
    FIRST such ``[`` onwards is withheld — the first, not the last, because the
    no-answer token itself starts ``[[`` and releasing its leading bracket would
    leak a stray character. A literal bracket in prose is therefore delayed by at
    most one window, never dropped.
    """
    window = max(0, len(text) - _HOLDBACK_CHARS)
    at = text.find("[", window)
    return len(text) if at == -1 else at


class DeltaFilter:
    """Incremental scrubber for the text emitted as ``delta`` frames.

    The caller keeps accumulating the RAW model text for the verifier (which must
    see exactly what the model wrote); this only shapes the *preview*. Stateful
    because a marker can straddle two stream chunks.
    """

    __slots__ = ("_buf",)

    def __init__(self) -> None:
        self._buf = ""

    def feed(self, chunk: str) -> str:
        """Scrubbed text that is safe to send now ("" when all of it is pending)."""
        self._buf = _SUPPRESS_RE.sub("", self._buf + (chunk or ""))
        at = _emit_upto(self._buf)
        out, self._buf = self._buf[:at], self._buf[at:]
        return out

    def flush(self) -> str:
        """Remaining scrubbed text; call once the model stream has ended."""
        out = _SUPPRESS_RE.sub("", self._buf)
        self._buf = ""
        return out


def _normalize_claim(value: str) -> str:
    """Canonical form of one claim token: drop the ``%``/rank decoration and the
    Vietnamese thousands dots so the two sides compare on the digits."""
    token = (value or "").strip().lower()
    if token.startswith("top-"):
        token = token[4:]
    token = token.rstrip("%")
    if _GROUPED_RE.match(token):
        token = token.replace(".", "")
    return token


def _claim_set(text: str) -> set[str]:
    from .eval.grounding import extract_atomic_claims

    return {
        _normalize_claim(claim.value)
        for claim in extract_atomic_claims(text or "")
        if _normalize_claim(claim.value)
    }


# ── per-sentence citation (R-6 / T-5) ────────────────────────────────────────

#: Split a line into sentences at a terminal . ! ? followed by whitespace. A
#: grouped number ("1.500.000") has NO space after its inner dots, so it is never
#: split there; a decimal mid-number is likewise safe.
#: Not after a one-letter abbreviation ("liên hệ P. Nhân sự", "TP. HCM" is 2+).
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])(?<![\s(][A-ZĐ]\.)\s+")
#: Paragraph/line boundaries — the persona opener and closer arrive as their own
#: lines (``kb_persona.faq_reply`` joins parts with a blank line).
_LINE_SPLIT_RE = re.compile(r"\n+")
#: A fragment is a CONTENT sentence (must be cited) only when it has a real word —
#: an alphabetic run of ≥2 letters. A bare number, a lone ``[c:id]`` marker, a
#: bullet dash or punctuation is not a standalone claim needing its own citation.
_HAS_WORDS_RE = re.compile(r"[^\W\d_]{2,}", re.UNICODE)


def split_sentences(text: str) -> list[str]:
    """Sentences of ``text`` (terminal .!? + space; grouped numbers never split).

    Shared with the mock composer double so it cites exactly what the verifier
    now requires (DRY)."""
    return [s for s in _SENTENCE_SPLIT_RE.split(text or "") if s.strip()]


#: Trailing decoration a lead-in may carry after its colon ("…như sau nè: ✨").
_TRAILING_DECOR_RE = re.compile(r"[\s\u2600-\u27BF\U0001F300-\U0001FAFF\uFE0F]+$")


#: How many following lines a lead-in may introduce.
_LEAD_IN_WINDOW = 8
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+•]|\d{1,2}[.)]|[a-zđ][.)])\s+", re.IGNORECASE)


def _is_list_lead_in(line: str, following: list[str],
                     by_id: dict[int, dict[str, Any]] | None = None) -> bool:
    """A line that only INTRODUCES the cited list after it ("…theo 2 cách sau:").

    Exempt from its own marker only when all hold, so the carve-out cannot launder
    a fact: it ends with a colon (decoration aside); the block that follows (list
    items, or the next line when there are none) carries a citation; and every
    figure it states is either the COUNT of those items ("2 cách", "03 trường hợp")
    or — when ``by_id`` is given — PROVEN to appear in the chunks THAT BLOCK cites
    (stricter attribution, not relaxation: check 3 already proved every figure is in
    the union of cited chunks). Measured 2026-10-11: 142/150 per-sentence rejections
    were this shape; count-only then refused the "one of N" idiom (3 of 6 fails).
    """
    head = _TRAILING_DECOR_RE.sub("", line.strip())
    if not head.endswith(":"):
        return False
    # The introduced block: list items when the model uses them, otherwise the
    # next few lines (bold headings, tables, "Tết: …" rows) up to the next lead-in.
    block: list[str] = []
    for ln in following[:_LEAD_IN_WINDOW]:
        if block and _TRAILING_DECOR_RE.sub("", ln.strip()).endswith(":") \
                and not _LIST_ITEM_RE.match(ln):
            break
        block.append(ln)
    if not block or not any(CITATION_RE.search(ln) for ln in block):
        return False
    items = sum(1 for ln in block if _LIST_ITEM_RE.match(ln))
    allowed = {str(items), f"{items:02d}"} if items else set()
    figures = _claim_set(strip_markers(head))  # a marker id is never a figure
    if figures <= allowed:
        return True
    if by_id is None:
        return False
    ids = {cid for ln in block for cid in parse_markers(ln)} & set(by_id)
    grounded = _claim_set(" \n ".join(str(by_id[c].get("text") or "") for c in ids))
    return figures <= (allowed | grounded)


def _first_uncited_sentence(
    text: str, by_id: dict[int, dict[str, Any]] | None = None,
) -> str | None:
    """First content sentence lacking a ``[c:id]`` marker, or ``None`` if every
    content sentence is cited (R-6 / T-5).

    A whole line — or a split sentence — that EXACTLY matches a closed persona
    frame line (:data:`~services.runtime.ai.kb_persona.PERSONA_FRAME_LINES`) is
    exempt: those openers/closers state no fact. A model-invented opener is NOT in
    that closed list, so an added un-cited commentary line still fails.

    ``by_id`` (this turn's hits) lets a lead-in state a figure proven in its own
    block's chunks; omitted, it may state only the item count.

    Marker placement is tolerated both ways: a marker INSIDE the sentence
    ("…năm [c:1].") and the trailing convention ("…năm. [c:1] …") where the marker
    opens the NEXT fragment both count as citing the sentence — otherwise a
    perfectly-cited answer would false-fail on punctuation spacing alone."""
    lines = [ln for ln in _LINE_SPLIT_RE.split(text or "") if ln.strip()]
    for idx, line in enumerate(lines):
        if not line.strip() or line.strip() in PERSONA_FRAME_LINES:
            continue
        if _is_list_lead_in(line, lines[idx + 1:], by_id):
            continue
        sentences = split_sentences(line)
        for i, sentence in enumerate(sentences):
            s = sentence.strip()
            if not s or s in PERSONA_FRAME_LINES:
                continue
            if not _HAS_WORDS_RE.search(s):
                continue  # pure number / marker / punctuation — not a claim
            if CITATION_RE.search(s):
                continue
            if i == len(sentences) - 1 and _is_list_lead_in(s, lines[idx + 1:], by_id):
                continue  # "… [c:1]. Cụ thể như sau:" — lead-in closing a cited line
            # Trailing-marker convention: the citation opens the NEXT fragment.
            nxt = sentences[i + 1].lstrip() if i + 1 < len(sentences) else ""
            if nxt.startswith("[") and CITATION_RE.match(nxt):
                continue
            return s
    return None


#: A list ordinal at line start ("1.", "2)", "**3." in a bold heading) is layout,
#: not a policy figure — counting it as a claim rejected well-cited numbered lists.
_LIST_ORDINAL_RE = re.compile(r"(?m)^(\s*(?:[*_]{1,2})?)\d{1,2}[.)](?=\s)")


def _strip_list_ordinals(text: str) -> str:
    return _LIST_ORDINAL_RE.sub(r"\1", text or "")


def verify_answer(
    text: str, hits: Sequence[dict[str, Any]],
) -> VerifyResult:
    """Run the deterministic checks over a composed answer.

    ``hits`` is the retrieved set of THIS turn (``KnowledgeRetriever.search``
    output); only the chunks the answer actually cites are used as the grounding
    corpus, so citing a weakly-related chunk cannot launder a number that lives
    in a different one.
    """
    answer = text or ""
    if _SENTINEL_RE.search(answer) or _BARE_SENTINEL_RE.search(answer):
        return VerifyResult(
            False, REASON_LEFTOVER_SENTINEL,
            detail=tuple(sorted(set(_SENTINEL_RE.findall(answer))
                                | set(_BARE_SENTINEL_RE.findall(answer)))),
        )
    cited = parse_markers(answer)
    if not cited:
        return VerifyResult(False, REASON_NO_MARKER)
    by_id = {int(hit["chunk_id"]): hit for hit in hits if hit.get("chunk_id") is not None}
    unknown = [cid for cid in cited if cid not in by_id]
    if unknown:
        return VerifyResult(
            False, REASON_UNKNOWN_CITATION, cited_ids=tuple(cited),
            detail=tuple(str(cid) for cid in unknown),
        )
    source = " \n ".join(str(by_id[cid].get("text") or "") for cid in cited)
    grounded = _claim_set(source)
    # Markers themselves are numeric; strip them before claim extraction or every
    # chunk id would be read as a claim about the policy.
    ungrounded = sorted(_claim_set(_strip_list_ordinals(strip_markers(answer))) - grounded)
    if ungrounded:
        return VerifyResult(
            False, REASON_UNGROUNDED_CLAIM, cited_ids=tuple(cited),
            detail=tuple(ungrounded),
        )
    # R-6 / T-5: every content sentence must be cited; only closed-list persona
    # opener/closer lines are exempt. Catches an added un-cited commentary sentence
    # that carries no number (so the grounded-claim check above would miss it).
    uncited = _first_uncited_sentence(answer, by_id)
    if uncited is not None:
        return VerifyResult(
            False, REASON_UNCITED_SENTENCE, cited_ids=tuple(cited),
            detail=(uncited[:160],),
        )
    return VerifyResult(True, "", cited_ids=tuple(cited))


# ── progressive-streaming segmentation (T-14) ────────────────────────────────
# A streamed answer is released sentence-by-sentence, but ONLY after the SAME
# deterministic checks that gate the whole answer have passed on the growing
# prefix (R-5/R-6: never show unverified text). These helpers decide WHERE the
# growing RAW text is safe to cut; the verification itself stays
# :func:`verify_answer`, re-run by :mod:`kb_answer_progressive` on each stable
# prefix — so there is ONE verifier, used both whole-answer and incrementally.


def _closed_sentence_cut(text: str, *, allow_eof: bool) -> int:
    """Largest index at which ``text`` ends a COMPLETE, CITED sentence or line.

    The tail after the last sentence terminator (``.!?`` + whitespace) or newline
    is still being written, so it is excluded. Each candidate boundary is then
    SETTLED over a trailing citation marker (:func:`_settle_cut`): the composer
    writes ``sentence. [c:id]``, so a cut landing between a sentence and its
    trailing marker would make the prefix verifier see an uncited sentence —
    include the marker instead, or (while it is still arriving) drop that boundary.

    When ``allow_eof`` is false (mid-stream), a candidate that reaches the very END
    of the buffer is also dropped: a sentence whose terminator is the last thing
    received may still gain a trailing ``[c:id]`` (or more text), so it is held
    until a successor character proves it closed. Grouped numbers never split."""
    candidates = {0}
    for m in _LINE_SPLIT_RE.finditer(text):
        candidates.add(m.end())
    for m in _SENTENCE_SPLIT_RE.finditer(text):
        candidates.add(m.end())
    best = 0
    for c in candidates:
        settled = _settle_cut(text, c)
        if settled is None:
            continue  # a citation marker is still arriving at this boundary
        if not allow_eof and settled >= len(text):
            continue  # sentence runs to EOF — hold until a successor char arrives
        if settled > best:
            best = settled
    return best


#: A marker still ARRIVING at the cut: ``[``, ``[c:``, ``[c:12``, or a part-streamed
#: id LIST (``[c:1481,``) with no ``]`` yet. A ``[`` that cannot form a marker
#: ("[A") is prose, so a literal bracket is never held.
_FORMING_MARKER_RE = re.compile(r"\[\s*c?\s*:?\s*\d*(?:\s*,\s*\d*)*\s*$")


def _settle_cut(text: str, cut: int) -> int | None:
    """Adjust ``cut`` so it never splits a sentence from its trailing ``[c:id]``.

    A citation marker immediately AFTER ``cut`` belongs to the sentence BEFORE it
    (trailing-marker convention), so advance past every complete trailing marker.
    Return ``None`` when a marker is still forming at ``cut`` (that boundary is not
    safe yet — hold the sentence); a literal bracket in prose keeps ``cut``."""
    while cut < len(text):
        rest = text[cut:]
        stripped = rest.lstrip()
        if not stripped.startswith("["):
            return cut
        m = CITATION_RE.match(stripped)
        if m:
            cut += (len(rest) - len(stripped)) + m.end()
            continue  # a second marker may follow (multi-citation sentence)
        if _FORMING_MARKER_RE.match(stripped):
            return None  # a citation marker is arriving — do not cut here yet
        return cut  # a literal bracket in prose — safe to cut
    return cut


def _retreat_before_open_list(text: str, cut: int) -> int:
    """Pull ``cut`` back before a trailing, still-OPEN list block.

    A list lead-in ("…theo 2 cách sau:") is verifiable only once its block is
    complete — the count and the items' citations are checked against the WHOLE
    block (R-6, :func:`_is_list_lead_in`). While streaming we cannot know the
    block is finished, so a trailing lead-in / list-item run is held until a
    non-list line follows it (or the stream ends, when ``stable_boundary`` passes
    ``final``). Returns the block's start, or ``cut`` when the tail is not an open
    list."""
    head = text[:cut]
    offs = [0]
    for m in re.finditer("\n", head):
        offs.append(m.end())
    rows = [
        (s, head[s:(offs[i + 1] if i + 1 < len(offs) else len(head))].rstrip("\n"))
        for i, s in enumerate(offs)
    ]
    j = len(rows) - 1
    while j >= 0 and not rows[j][1].strip():
        j -= 1
    if j < 0:
        return cut
    start: int | None = None
    k = j
    while k >= 0 and _LIST_ITEM_RE.match(rows[k][1]):
        start = rows[k][0]
        k -= 1
    if k >= 0 and _TRAILING_DECOR_RE.sub("", rows[k][1].strip()).endswith(":"):
        start = rows[k][0]  # the lead-in that introduces the held items
    elif start is None and _TRAILING_DECOR_RE.sub("", rows[j][1].strip()).endswith(":"):
        start = rows[j][0]  # a lone trailing lead-in with no items yet
    return min(cut, start) if start is not None else cut


def stable_boundary(text: str, *, final: bool) -> int:
    """Index up to which ``text`` is a STABLE prefix to verify + release (T-14).

    Everything before the returned index is complete, verifiable units; the tail
    after it may still be growing (an unfinished sentence, or an open list block)
    and must be held, so the deterministic verifier is never run — and a sentence
    never released — on half a unit. At ``final`` the whole text is stable."""
    if final:
        return len(text)
    if not text:
        return 0
    cut = _closed_sentence_cut(text, allow_eof=False)
    if cut <= 0:
        return 0
    return _retreat_before_open_list(text, cut)


def count_content_sentences(text: str) -> int:
    """Number of claim-bearing sentences in ``text`` (output-guard batch sizing).

    Mirrors the verifier's own line→sentence segmentation; a pure number, a lone
    marker or a bullet glyph is not counted (it is not a standalone claim)."""
    n = 0
    for line in _LINE_SPLIT_RE.split(text or ""):
        if not line.strip():
            continue
        for sentence in split_sentences(line):
            if _HAS_WORDS_RE.search(sentence):
                n += 1
    return n


__all__ = [
    "CITATION_RE", "REASON_LEFTOVER_SENTINEL", "REASON_NO_MARKER",
    "REASON_UNCITED_SENTENCE", "REASON_UNGROUNDED_CLAIM", "REASON_UNKNOWN_CITATION",
    "DeltaFilter", "VerifyResult", "count_content_sentences", "parse_markers",
    "split_sentences", "stable_boundary", "strip_markers", "to_display_text",
    "verify_answer",
]
