"""R-10 — the ONE stage that turns a certified answer into the text a human reads.

Before this module the display rules were spread over six call sites
(``kb_answer_progressive`` ×3, ``kb_condition_audit`` ×2, ``kb_answer_cache``,
``kb_answer_stages`` → ``kb_persona.faq_reply``), each re-assembling the same
pipeline by hand. Three defects in the dialog gate came straight out of that
(TD-0506): punctuation debris a removal left behind (``,,.`` / ``, .`` —
probe 82 of 2023 replies), a second opener when the model wrote its own frame
line in front of the one CODE adds (``conversations_with_multiple_openers``), and
a stacked label when the condition audit pasted ``Lưu ý thêm:`` in front of a
quote that already opened with ``Lưu ý:``. None of them is a model problem: the
text is grounded and verified, and it still reads wrong — so the fix is a
deterministic stage at the one boundary where display text is produced
(``.kiro/steering/rules.md`` §0: **Validation** + **Orchestration**, never "ask
the model to write cleaner prose").

Two public doors, and every call site uses one of them:

:func:`display_body`
    RAW composed text (``[c:id]`` markers intact) → the display BODY: markers and
    Markdown flattened (:func:`kb_answer_verify.to_display_text`), spreadsheet
    coordinates named or dropped (R-3, :mod:`kb_cell_coords`), the reader
    addressed as Tím addresses them (R-9, :mod:`kb_address`), punctuation
    normalised (:func:`punct_normalize`). No persona frame — the frame belongs to
    the CONVERSATION, not to the answer (G1).
:func:`display_reply`
    body → the reply that ships: any frame line the model wrote itself removed
    (:func:`frame_strip`), then Tím's own opener/closer added by
    :func:`kb_persona.faq_reply` (still the one owner of the voice).

**The invariant that constrains everything here:** the streamed preview and the
final ``done.reply`` must be the SAME BYTES for the text they share, because the
composer ships display text per verified sentence
(:func:`kb_answer_progressive._emit_verified` slices the next batch off the
previous full display). So :func:`display_body` is **pure**, **idempotent** and
**prefix-stable at a sentence boundary** — all three have tests, and a change
here that breaks one of them makes streamed text jump.

``done.reply`` may still be SHORTER than the preview on an ``answered`` turn
(OQ-11 (a), B 2026-10-19): :func:`frame_strip` and the R-7 prune both remove text
AFTER a prefix has shipped. The FE contract already carries that — ``useKbChat``
replaces the whole bubble from ``done.reply`` unconditionally
(``services/ui-v2/src/components/kb/useKbChat.ts``: ``text: done.reply ||
prev.text``) — which is what makes "only show a sentence once it has passed the
gates" compatible with "the authoritative text wins at ``done``".
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from . import metrics as _ai_metrics

from . import kb_address
from . import kb_persona
from .kb_answer_verify import split_sentences, to_display_text
from .kb_scope import fold

#: A frame line is short. Above this a ``:``-terminated line is prose, and prose
#: that introduces the answer is part of the answer. (Moved from
#: ``eval/kb_golden_dialog_rules`` with :func:`frame_kind` — see that function.)
MAX_FRAME_WORDS = 20

#: How similar a candidate sentence may be to one the reader ALREADY sees before
#: it counts as the same clause said twice (:func:`already_said`). Jaccard over
#: 4-character shingles of the folded text (:func:`kb_scope.fold`): robust to a
#: dropped diacritic, a comma or one swapped word, which is how a composer
#: paraphrases a passage it copied. 0.85 keeps a genuinely different clause from
#: the same section (same vocabulary, different condition) out of the bucket.
DUPLICATE_TAU = 0.85
_SHINGLE = 4

_CITATION_MARKER = re.compile(r"\[c:", re.IGNORECASE)
_DIGIT = re.compile(r"\d")
_BLOCK_SPLIT = re.compile(r"\n\s*\n")

#: What :func:`frame_strip` did, by action — a bounded label set.
#: ``curated`` the model echoed one of Tím's own lines · ``meta`` it announced the
#: answer instead of giving it (:func:`meta_lead_in`) · ``heuristic`` it invented
#: a frame-shaped line and code was adding a real opener · ``kept_unverified`` the
#: removal did not re-verify, so the certified text shipped unchanged (the
#: fail-loud fallback R-10 asks for; non-zero here means the heuristic is reaching
#: text that carries claims and should be read as a bug signal, not as noise).
FRAME_STRIP = _ai_metrics.KB_DISPLAY_FRAME_STRIP  # declared once in ai/metrics.py (T-3)
ACTION_CURATED = "curated"
ACTION_HEURISTIC = "heuristic"
ACTION_META = "meta"
ACTION_KEPT_UNVERIFIED = "kept_unverified"

# ── punctuation (R-10: ONE definition, §6.4) ─────────────────────────────────

#: Leftovers a REMOVAL creates, applied IN ORDER; each is a pure tidy-up of
#: whitespace or punctuation, never a content change.
#:
#: Rows 1-9 are the table that used to live in ``kb_cell_coords._TIDY`` (a
#: coordinate removal leaves an emptied bracket, a doubled separator, a space
#: before punctuation, a line that now opens on a comma). It moved HERE because
#: marker removal (:func:`kb_answer_verify.strip_markers`) and the address rewrite
#: (:mod:`kb_address`) leave exactly the same debris, and only a turn that
#: happened to contain a cell coordinate was ever cleaned — which is why the probe
#: still found ``,,.`` in 82 replies. ``kb_cell_coords`` now calls
#: :func:`punct_normalize` instead of keeping its own copy.
#:
#: Rows 6-8 are R-10's additions: a doubled mark (``",,"`` → ``","``) and a comma
#: stranded in front of real punctuation (``", ."`` → ``"."``). The ellipsis is
#: CONTENT, not debris, so ``"..."`` is carved out of the doubling rule (``".."``
#: and ``"...."`` are debris, three dots are a pause the author wrote) — the
#: spec's bare ``([.,;:!?])\1+`` would have eaten it.
#:
#: **Order matters and is proven by test:** the comma repair must run BEFORE the
#: orphan-punctuation row, or ``"dinh ,, . Muc"`` collapses to ``", "`` first and
#: the orphan row then deletes the REAL full stop behind it (caught on the first
#: smoke run of this table).
_PUNCT: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\(\s*\)"), ""),
    (re.compile(r"\[\s*\]"), ""),
    (re.compile(r"\s+([,.;:!?)\]])"), r"\1"),
    (re.compile(r"([(\[])\s+"), r"\1"),
    (re.compile(r"(,\s*){2,}"), ", "),
    (re.compile(r"([,;:!?])\1+"), r"\1"),
    (re.compile(r"(?<!\.)(?:\.{2}|\.{4,})(?!\.)"), "."),
    (re.compile(r",[ \t]*([.;:!?])"), r"\1"),
    # Nothing precedes it but whitespace ⇒ it is a leftover, not punctuation of a
    # word: a numbered line ("2. …") and a colon after a word are both preceded by
    # a non-space and are therefore untouched.
    (re.compile(r"(?m)(?<!\S)[.,;:!?]+(?=\s|$)"), ""),
    (re.compile(r"(?m)^[\s,;:]+"), ""),
    (re.compile(r"[ \t]{2,}"), " "),
    (re.compile(r"[ \t]+\n"), "\n"),
    (re.compile(r"\n{3,}"), "\n\n"),
)


def punct_normalize(text: str) -> str:
    """``text`` with the punctuation debris of a removal cleaned up.

    Pure, idempotent and prefix-stable at a sentence boundary — the three
    properties the streaming invariant rests on (see the module docstring), each
    locked by a test in ``test_kb_display.py``. Every rule is local to one
    sentence: none of them matches across a terminal ``.``/``!``/``?``, so
    normalising a verified prefix yields exactly the prefix of the full
    normalisation.

    It never changes a word, a figure or a date — only whitespace and the
    punctuation marks :data:`_PUNCT` lists.
    """
    out = text or ""
    for pattern, repl in _PUNCT:
        out = pattern.sub(repl, out)
    return out


def display_body(raw: str, *, coord_labels: Sequence[str] = ()) -> str:
    """RAW composed text → the display BODY (no persona frame). The ONE gate.

    ``coord_labels`` are this turn's spreadsheet row labels
    (:func:`kb_cell_coords.labels_from_hits`) so a coordinate the answer copied
    out of a legacy passage is NAMED where the evidence identifies exactly one
    row, and dropped otherwise (R-3).

    Order is deliberate: markers and Markdown go first (the verifier has already
    seen the text with them), then the two content-preserving rewrites, then the
    punctuation tidy — which has to be LAST because it is what repairs the debris
    the rewrites leave behind.
    """
    # Lazy: kb_cell_coords imports punct_normalize FROM here (it owns the
    # coordinate rule, this module owns the punctuation rule), so importing it at
    # module level would close a cycle. A sys.modules hit after the first call.
    from . import kb_cell_coords

    plain = kb_cell_coords.scrub(to_display_text(raw), coord_labels)
    return punct_normalize(kb_address.normalized(plain)).strip()


def already_said(quote: str, body: str) -> bool:
    """Does ``body`` already state ``quote``? Pure (R-10).

    Two legs, both cheap. The quote is LITERALLY in the body (folded) — the
    composer copied the passage and something offered the same sentence back — or
    it is within :data:`DUPLICATE_TAU` of one of the body's sentences, which is
    the paraphrase case. Per SENTENCE, not against the whole body: a short clause
    compared to a long answer would dilute to nothing.

    Lives at the display stage because it answers a display question — "has the
    reader already read this?" — and its first caller
    (:func:`kb_condition_audit.accepted_quotes`) is not the last: appending a
    clause somebody just read is not wrong, it is noise with a label on it
    ("Lưu ý thêm: <the sentence above>"), in the one place the audit is supposed
    to add value.
    """
    folded_quote = fold(quote)
    folded_body = fold(body)
    if not folded_quote or not folded_body:
        return False
    if folded_quote in folded_body:
        return True
    return any(
        _similarity(folded_quote, fold(sentence)) >= DUPLICATE_TAU
        for line in (body or "").splitlines()
        for sentence in split_sentences(line))


def _shingles(folded: str) -> frozenset[str]:
    """4-character shingles of already-folded text (``{text}`` when shorter)."""
    if len(folded) <= _SHINGLE:
        return frozenset({folded}) if folded else frozenset()
    return frozenset(folded[i:i + _SHINGLE]
                     for i in range(len(folded) - _SHINGLE + 1))


def _similarity(folded_a: str, folded_b: str) -> float:
    """Jaccard overlap of the two texts' shingles (0.0 when either is empty)."""
    a, b = _shingles(folded_a), _shingles(folded_b)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


# ── "is this line a frame?" — ONE definition, production-side (§6.4) ─────────


def blocks(text: str) -> list[str]:
    """Blank-line-separated blocks of ``text``, stripped, empties dropped.

    :func:`kb_persona.faq_reply` joins opener / body / closer with a blank line,
    so a block is the unit a frame line occupies. Moved here from
    ``eval/kb_golden_dialog_rules.paragraphs``, which now imports it: the gate
    that MEASURES openers and the stage that REMOVES them must read the same
    shape, or the gate stops measuring the fix.
    """
    return [block.strip() for block in _BLOCK_SPLIT.split(text or "")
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

    Lived in ``eval/kb_golden_dialog_rules`` until R-10 and moved to production
    unchanged (same signature, same tests): the dialog gate counts a reply's
    openers with this rule, and :func:`frame_strip` removes one with it — two
    copies of "what an opener looks like" is exactly the drift §6.4 forbids.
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


# ── "did the model ANNOUNCE the answer instead of giving it?" (R-10) ─────────

#: A leading bullet, so a lead-in written behind one is still read as the line it
#: is. Shared with the gate (``eval/kb_golden_dialog_rules``) for the same reason
#: :func:`frame_kind` is: two copies of "where does the line start" drift apart.
BULLET = re.compile(r"^[\s\-–—•*·>]+")

#: Verbs that aim a SPEAKING act at the reader — "trả lời / giải đáp / gửi …".
#: Folded (:func:`kb_scope.fold`), so a diacritic-free paraphrase is the same
#: verb. DATA: a new synonym is one entry and no change to the rule.
SPEECH_VERBS: tuple[str, ...] = (
    "tra loi", "giai dap", "giai thich", "gui", "cung cap", "huong dan", "chia se",
)
#: The politeness marker that turns such a verb into a PERFORMATIVE ("xin [phép]
#: …" = "allow me to …"). Load-bearing, not decoration: without it the same verb
#: is ordinary content a reply MUST keep — "anh chị có thể **gửi** thông tin vào
#: FPT Chat" is an instruction, and "không cần **gửi** mail **xin hướng dẫn**
#: nữa" is a fact. Both are live lines from the runs this rule was measured on.
SPEECH_OFFER = "xin"
#: How Tím refers to itself as the speaker. ``minh`` is deliberately absent: in
#: this persona it usually means the READER ("mình có thể làm theo cách sau ạ:").
SPEECH_SELF: tuple[str, ...] = ("tim", "em")
#: How such a line announces the answer that follows, or addresses its reader.
SPEECH_ANNOUNCE: tuple[str, ...] = ("nhu sau", "sau day", "anh chi")
#: Bound on the filler BETWEEN the parts — what makes this a speech act and not a
#: phrase list: "xin gửi anh chị thông tin **về một số định mức Chế độ Công đoàn
#: viên** như sau ạ" is the same act as "xin gửi … thông tin như sau". A scan over
#: untrusted text always gets a bound (and the bound is what keeps a two-sentence
#: content line from being glued into a match).
SPEECH_GAP = 40

_GAP = rf".{{0,{SPEECH_GAP}}}?"
_META_LEAD_IN = re.compile(
    # (a) performative: "xin [phép] …" + a speaking verb → "allow me to answer".
    rf"\b{SPEECH_OFFER}\b{_GAP}\b(?:{'|'.join(SPEECH_VERBS)})\b"
    # (b) Tím speaking to the reader: self-reference + verb + "như sau" / "anh chị".
    rf"|\b(?:{'|'.join(SPEECH_SELF)})\b{_GAP}\b(?:{'|'.join(SPEECH_VERBS)})\b"
    rf"{_GAP}\b(?:{'|'.join(SPEECH_ANNOUNCE)})\b"
    # (c) nominal: "câu trả lời là / như sau" — the answer announced as a subject.
    rf"|\bcau tra loi\b{_GAP}\b(?:la|nhu sau)\b",
    re.DOTALL)


def meta_lead_in(line: str) -> bool:
    """Does ``line`` ANNOUNCE the answer instead of giving it? (ONE rule, §6.4)

    The shape, not a phrase list: a ``:``-terminated line that states no fact and
    performs a SPEAKING ACT on the reader — a speaking verb
    (:data:`SPEECH_VERBS`) carried by the politeness marker
    (:data:`SPEECH_OFFER`), or by Tím naming itself and then announcing what
    follows, with :data:`SPEECH_GAP` characters of room for a modifier between the
    parts. "Dạ, Tím xin trả lời anh chị ạ:" and "Tím xin gửi anh chị thông tin
    **về một số định mức Chế độ Công đoàn viên** như sau ạ:" are the same act and
    must classify the same — a phrase list classified the first as debris and let
    the second through, so a reworded lead-in passed a gate set to zero
    (TD-0574). It stays OUT of a legitimate list lead-in ("… theo các cách sau:",
    "Các hình thức kỷ luật gồm:"): nobody is speaking there, the line introduces
    the content.

    Pure, and read by BOTH sides of the same defect: :func:`leading_frame` removes
    such a line at the display stage, and the dialog gate's
    ``artefact_labels`` counter classifies one with this function
    (``eval/kb_golden_dialog_rules.lead_in_kind``). Measured over 4396 live reply
    lines of seven golden runs: 8 matches, all of them this defect, none of them
    content, and nothing the old phrase list caught is lost.
    """
    candidate = (line or "").strip()
    if not candidate.endswith(":") or states_fact(candidate):
        return False
    return bool(_META_LEAD_IN.search(fold(BULLET.sub("", candidate))))


def frame_lines_in(reply: str) -> set[str]:
    """Persona frame lines in the FIRST or LAST block of ``reply``.

    The two positions CODE can put one (:func:`kb_persona.faq_reply` joins
    ``opener``/``body``/``closer`` with blank lines). Scanning the whole reply —
    which is what :func:`kb_persona.frames_used` used to do — lets a curated line
    QUOTED inside a body ("văn bản ghi: Tím tra được rồi nè:") count as "this
    thread already had its greeting", and then no later answer in the thread can
    ever open. Restricting it to the two real positions keeps the lookup a closed
    set AND keeps it about where the frame actually sits.
    """
    found = blocks(reply)
    seen: set[str] = set()
    for block in {0, len(found) - 1}:
        if block < 0:
            continue
        for line in found[block].splitlines():
            stripped = line.strip()
            if stripped in kb_persona.PERSONA_FRAME_LINES:
                seen.add(stripped)
    return seen


# ── frame_strip: the model must not write the frame (R-10) ────────────────────


@dataclass(frozen=True)
class FrameStrip:
    """Result of :func:`frame_strip`: the text to use, what was removed, and the
    re-verification that cleared the removal (``None`` when nothing was removed or
    no verifier was offered)."""

    text: str
    line: str = ""
    result: Any = None


def leading_frame(text: str, *, adding_opener: bool,
                  provable: bool = False) -> str:
    """The frame line at the HEAD of ``text`` that must not ship, or ``""``.

    Three legs, and they carry different risk:

    * **curated** (always) — the model echoed one of Tím's own lines. Those are
      fact-free by construction and the verifier already exempts them
      (:data:`kb_persona.PERSONA_FRAME_LINES`), so removing one cannot unground
      an answer.
    * **meta lead-in** (when ``provable``) — the model ANNOUNCED the answer
      instead of giving it (:func:`meta_lead_in`): "Dạ anh chị ơi, em xin trả lời
      về vấn đề này ạ:". Debris whether or not code adds an opener, which is the
      generic gap that let one ship: the heuristic leg below only runs when a
      greeting is due, and on the SECOND answer of a thread no greeting is due
      (G1), so a turn-2 reply kept its announcement and the dialog gate
      (``artefact_labels``, threshold 0) read it (TD-0567/TD-0576).
    * **frame-shaped** (when ``adding_opener`` and ``provable``) — the model
      invented its own opener in front of the one CODE is about to add, which is
      the double-greeting defect and *only* that: a short fact-free ``:``-line is
      otherwise a legitimate list lead-in, so it is removed only when a real
      opener is replacing it.

    ``provable`` says the caller can re-prove what is left (:func:`frame_strip`
    passes ``verify is not None``). Both guessing legs need it: that is what keeps
    the T1 door — a curated FAQ body served verbatim, R-32 — down to the curated
    leg alone, because it has no verifier to offer.
    """
    found = blocks(text)
    if not found:
        return ""
    head, _, rest = found[0].partition("\n")
    first = head.strip()
    if first in kb_persona.PERSONA_FRAME_LINES:
        return first
    if not provable:
        return ""
    has_body = bool(rest.strip()) or len(found) > 1
    if has_body and meta_lead_in(first):
        return first
    if not adding_opener:
        return ""
    return first if frame_kind(
        first, frame_lines=kb_persona.PERSONA_FRAME_LINES,
        has_body=has_body) == "heuristic" else ""


def frame_strip(
    text: str, *, adding_opener: bool = False,
    verify: Callable[[str], Any] | None = None,
) -> FrameStrip:
    """``text`` without the frame line the MODEL wrote at its head (R-10).

    **Fail-loud fallback, as R-10 requires:** when ``verify`` is given the
    stripped text goes back through it — the one real verifier
    (:func:`kb_answer_verify.verify_answer`), not a reduced copy — and a result
    that is not ``ok`` keeps the CERTIFIED text byte-for-byte. A removal may
    never cost a grounded answer, so "could not re-prove it" degrades to "ship
    what was proven" and is counted on
    ``agentos_kb_display_frame_strip_total{action="kept_unverified"}``.

    Without a ``verify`` callable only the CURATED leg runs: display text carries
    no ``[c:id]`` marker, so nothing there can be re-verified, and guessing on
    unverifiable text is how a lead-in ("Các bước gồm:") would silently lose its
    list's introduction. That is why the composer strips on RAW text (where the
    verifier works) and the display door only removes echoes of Tím's own lines —
    and why a curated FAQ body (T1, served verbatim under R-32) is never touched
    by the two guessing legs: that door offers no verifier.
    """
    line = leading_frame(text, adding_opener=adding_opener,
                         provable=verify is not None)
    if not line:
        return FrameStrip(text)
    stripped = (text or "")[(text or "").find(line) + len(line):].lstrip("\n\t ")
    if not stripped.strip():
        return FrameStrip(text)  # the frame line WAS the whole answer
    curated = line in kb_persona.PERSONA_FRAME_LINES
    if not curated:  # a guess ⇒ a verifier exists (see ``leading_frame`` above)
        result = verify(stripped) if verify is not None else None
        if not getattr(result, "ok", False):
            FRAME_STRIP.labels(action=ACTION_KEPT_UNVERIFIED).inc()
            return FrameStrip(text)
        FRAME_STRIP.labels(
            action=ACTION_META if meta_lead_in(line) else ACTION_HEURISTIC).inc()
        return FrameStrip(stripped, line, result)
    FRAME_STRIP.labels(action=ACTION_CURATED).inc()
    return FrameStrip(stripped, line)


def display_reply(
    body: str, *, turn_id: str, question: str = "",
    prior_replies: Sequence[str] | None = (),
) -> str:
    """Display BODY → the reply that ships, in Tím's voice. The ONE door.

    Every tier goes through here — T1 verbatim FAQ, T2 composer, T2 cache replay —
    so "the model does not write the frame" is enforced once rather than at each
    call site. The voice itself still belongs to :func:`kb_persona.faq_reply`
    (which decides from ``prior_replies`` whether this thread gets an opener at
    all, G1); this function only guarantees the body it hands over does not
    already open with a frame line.
    """
    clean = frame_strip(body).text
    return kb_persona.faq_reply(
        clean, turn_id=turn_id, question=question, prior_replies=prior_replies)


__all__ = [
    "ACTION_CURATED", "ACTION_HEURISTIC", "ACTION_KEPT_UNVERIFIED", "ACTION_META",
    "BULLET", "DUPLICATE_TAU", "FRAME_STRIP", "MAX_FRAME_WORDS", "SPEECH_ANNOUNCE",
    "SPEECH_GAP", "SPEECH_OFFER", "SPEECH_SELF", "SPEECH_VERBS", "FrameStrip",
    "already_said", "blocks", "display_body", "display_reply", "frame_kind",
    "frame_lines_in", "frame_strip", "leading_frame", "meta_lead_in",
    "punct_normalize", "states_fact", "word_count",
]
