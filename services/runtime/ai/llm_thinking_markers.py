"""Strip a model's internal reasoning-channel markers out of visible text — ONE place.

Why this exists (AD-6, spec ``docs/specs/v3-teach-byot.html``): a self-hosted
open-weight model trained with a reasoning channel can emit its channel control
tokens into ``message.content`` instead of a separate field. The teach lane caught it
in production data — a persisted chat turn read::

    "<|channel>thought\\n<channel|><|channel>thought\\n<channel|>Em đã dựng xong đội …"

That is the model's *internal* channel leaking onto an end-user surface, and because
it lands in the stored transcript it is durable: every later turn re-reads it and the
user keeps seeing it.

Layering (rules §0 / §13.1.3): the fix belongs to the **gateway**, not to any one
feature. Both provider paths funnel their visible text through this module —
:func:`strip_thinking_markers` for the blocking call (``llm_openai_compat``) and
:class:`ThinkingMarkerFilter` for the streamed deltas (``llm_openai_compat_stream``) —
so a new caller cannot forget it and no consumer (chat, KB answer, intake extractor)
re-implements its own regex.

Rules the transform follows (deterministic, no model involved, no I/O):

* **Paired block → dropped whole.** ``<think>…</think>`` and the pipe-channel form
  ``<|channel>…<channel|>`` carry reasoning, so the content goes with the markers.
* **Non-final harmony channel → dropped up to the next control token**
  (``<|channel|>analysis<|message|>… <|end|>``).
* **Orphan control token → dropped, surrounding text KEPT.** An unclosed opener must
  never swallow a real answer; only the token (and the NAME that belongs to it — a
  channel name after ``<|channel|>``, a harmony role after ``<|start|>``) is removed.
* **Closed control-word list.** Arbitrary ``<|x|>`` / ``<tag>`` is real content and is
  left alone — the filter must not eat a user's angle brackets.
* **Streaming never retracts.** The incremental filter emits only the prefix that no
  later chunk can change (nothing after an unclosed opener, nothing that could still
  grow into a marker *or into the name a marker absorbs*), so a marker split across SSE
  frames can neither leak half of itself nor garble the answer around it.
* **Visible, not silent.** Every strip increments
  ``agentos_llm_thinking_markers_stripped_total{path}`` so an endpoint or model that
  STARTS leaking shows up on the dashboard instead of being quietly papered over.
"""
from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

#: Control words a stray ``<|…|>`` / ``<|…>`` / ``<…|>`` token may carry. Deliberately
#: CLOSED lists, split by WHICH NAME the token may absorb — one shared list used to let
#: ``<|message|>Final report…`` eat the word "Final" out of the answer:
#:
#: * ``channel`` → the channel name that names it (``<|channel|>final``),
#: * ``start`` / ``end`` / ``return`` → the harmony ROLE that follows (``<|start|>assistant``),
#: * the rest → the token only; whatever follows is the answer.
_CHANNEL_WORD = "channel"
_ROLE_PREFIX_WORDS = "start|end|return"
_PLAIN_CONTROL_WORDS = "message|think|thinking|thought|analysis|final|commentary"
_CHANNEL_NAMES = "thought|analysis|commentary|final"
#: Harmony role names. The role is control plane too, so the word right after a
#: ``<|start|>``-family token goes with the token — a bare ``assistant`` used to land in
#: the visible answer ("assistantassistantĐáp án").
_ROLE_NAMES = "assistant|user|system|developer|tool"


def _token_pattern(words: str) -> str:
    """The three spellings of one control token: ``<|w|>``, ``<|w>``, ``<w|>``."""
    return (rf"(?:<\|\s*(?:{words})\s*\|>|<\|\s*(?:{words})\s*>"
            rf"|<\s*(?:{words})\s*\|>)")


_CHANNEL_TOKEN = _token_pattern(_CHANNEL_WORD)
_ROLE_PREFIX_TOKEN = _token_pattern(_ROLE_PREFIX_WORDS)
_PLAIN_TOKEN = _token_pattern(_PLAIN_CONTROL_WORDS)

#: Reasoning wrappers whose CONTENT is internal — the whole block is dropped. Each entry
#: is ``(opener, full_block)``: the opener alone is what the streaming filter watches for
#: (text after an unclosed opener is still pending), the full pattern is what strips.
_BLOCKS: tuple[tuple[re.Pattern[str], re.Pattern[str]], ...] = (
    (
        re.compile(r"<\s*(?:think|thinking|reasoning)\s*>", re.IGNORECASE),
        re.compile(r"<\s*(think|thinking|reasoning)\s*>.*?<\s*/\s*\1\s*>",
                   re.DOTALL | re.IGNORECASE),
    ),
    (
        # ``<|channel>…<channel|>`` — opener carries the leading pipe, closer the
        # trailing one (both spellings seen on the same endpoint).
        re.compile(r"<\|\s*channel\s*>", re.IGNORECASE),
        re.compile(rf"<\|\s*channel\s*>\s*(?:{_CHANNEL_NAMES})?.*?<\s*channel\s*\|>",
                   re.DOTALL | re.IGNORECASE),
    ),
    (
        # harmony: a NON-final channel's message runs until the next control token.
        # The opener lists exactly the channels the block below DROPS — ``final`` is the
        # ANSWER channel, so it must not look like a block opener: an opener that can
        # never close freezes the streaming filter until flush (no streaming at all).
        re.compile(r"<\|channel\|>\s*(?:analysis|thought|commentary)\b", re.IGNORECASE),
        re.compile(
            r"<\|channel\|>\s*(?:analysis|thought|commentary)\b.*?"
            r"(?=<\|(?:start|end|return|channel)\|>|\Z)",
            re.DOTALL | re.IGNORECASE,
        ),
    ),
)

#: A lone control token (+ the name that belongs to it: a CHANNEL name after a channel
#: token, a harmony ROLE after a start/end/return token, nothing after the rest).
_ORPHAN_TOKEN = re.compile(
    rf"{_CHANNEL_TOKEN}\s*(?:(?:{_CHANNEL_NAMES})\b)?"
    rf"|{_ROLE_PREFIX_TOKEN}\s*(?:(?:{_ROLE_NAMES})\b)?"
    rf"|{_PLAIN_TOKEN}",
    re.IGNORECASE,
)
#: An unpaired reasoning tag: drop the tag, KEEP the text around it.
_ORPHAN_TAG = re.compile(r"<\s*/?\s*(?:think|thinking|reasoning)\s*>", re.IGNORECASE)

#: A control token at the very END of the text plus the word-run after it — the run may
#: still GROW into a name the strip absorbs, so the token is not settled yet.
_TRAILING_TOKEN_NAME = re.compile(
    rf"(?P<token>{_CHANNEL_TOKEN}|{_ROLE_PREFIX_TOKEN}|{_PLAIN_TOKEN})\s*(?P<run>[A-Za-z]*)$",
    re.IGNORECASE,
)
_CHANNEL_TOKEN_ONLY = re.compile(_CHANNEL_TOKEN, re.IGNORECASE)
_ROLE_PREFIX_TOKEN_ONLY = re.compile(_ROLE_PREFIX_TOKEN, re.IGNORECASE)
_CHANNEL_NAME_WORDS = tuple(_CHANNEL_NAMES.split("|"))
_ROLE_NAME_WORDS = tuple(_ROLE_NAMES.split("|"))

#: Longest marker-ish tail the streaming filter holds back while it may still grow
#: (``<|commentary|>`` and friends are ~15 chars; 32 leaves head-room).
_MAX_PARTIAL = 32


def _count(path: str, markers: int) -> None:
    """Count stripped markers; a metrics failure must never break a completion."""
    if markers <= 0:
        return
    try:
        from .metrics import LLM_THINKING_MARKERS_STRIPPED

        LLM_THINKING_MARKERS_STRIPPED.labels(path=path).inc(markers)
    except Exception:  # noqa: BLE001 - observability is never load-bearing
        pass


def _strip(text: str, *, trim: bool) -> tuple[str, int]:
    """``(clean_text, markers_removed)`` — the deterministic transform, no metrics.

    ``trim`` edge-trims the result (whole-answer path): a leak usually sits in FRONT of
    the answer and leaves the newline it came with. A STREAM must not trim — that would
    lose the space joining two deltas."""
    if not text or "<" not in text:
        return text, 0
    removed = 0
    out = text
    for _opener, block in _BLOCKS:
        out, hits = block.subn("", out)
        removed += hits
    for pattern in (_ORPHAN_TOKEN, _ORPHAN_TAG):
        out, hits = pattern.subn("", out)
        removed += hits
    if removed and trim:
        out = out.strip()
    return out, removed


def strip_thinking_markers(text: str, *, path: str = "blocking") -> str:
    """Visible text with every reasoning-channel marker (and its content) removed.

    Used by the blocking provider call. Text with no marker is returned UNCHANGED
    (same object) and counts nothing."""
    clean, removed = _strip(text, trim=True)
    _count(path, removed)
    return clean


def _first_unclosed_opener(text: str) -> int | None:
    """Earliest position in ``text`` where a block opener has NO closer yet (or
    ``None``). Everything from there on may still turn out to be reasoning."""
    best: int | None = None
    for opener, block in _BLOCKS:
        cursor = 0
        while (match := opener.search(text, cursor)) is not None:
            closed = block.match(text, match.start())
            if closed is None:
                if best is None or match.start() < best:
                    best = match.start()
                break
            cursor = closed.end()
    return best


def _unsettled_name_start(text: str) -> int | None:
    """Index of a trailing control token whose channel/role NAME may still be arriving.

    ``<|channel|>`` followed by ``"f"`` can still become ``final`` — a name the strip
    ABSORBS. Emitting the ``f`` and re-deriving the clean text one delta later moved the
    already-emitted prefix, and the user read ``"fnswer here"`` instead of
    ``"Answer here"``. Returns ``None`` as soon as the run can no longer become a name,
    so ordinary text right after a token still streams immediately.
    """
    match = _TRAILING_TOKEN_NAME.search(text)
    if match is None:
        return None
    token = match.group("token")
    if _CHANNEL_TOKEN_ONLY.fullmatch(token):
        names: tuple[str, ...] = _CHANNEL_NAME_WORDS
    elif _ROLE_PREFIX_TOKEN_ONLY.fullmatch(token):
        names = _ROLE_NAME_WORDS
    else:
        # This token absorbs nothing, so only a token still missing its ``>`` could grow
        # — and ``_pending_from`` already holds that back.
        names = ()
    run = match.group("run").lower()
    return match.start() if any(name.startswith(run) for name in names) else None


def _safe_cut(settled: str) -> int:
    """Where stripping may restart inside ``settled`` (a settled prefix of the turn)
    without changing the result, or ``0`` for nowhere: no marker may interact across it.

    With no ``<`` in ``settled`` there is no marker to interact with: cut at the end.
    Otherwise the cut sits right after a PUNCTUATION character that follows the last
    marker. Neither whitespace (a control token absorbs the whitespace after it, also
    once a block between them is dropped) nor a word character (a role/channel name
    ends at a word boundary that a later dropped block could move) is a stable edge.
    Every block before the cut must be closed, and no harmony analysis block may run
    to the cut (it ends at the NEXT control token, which may not have arrived yet)."""
    last_lt = settled.rfind("<")
    if last_lt < 0:
        return len(settled)
    close = settled.find(">", last_lt)
    if close < 0:
        return 0
    cut = next((q for q in range(len(settled), close + 1, -1)
                if not settled[q - 1].isspace() and not settled[q - 1].isalnum()
                and settled[q - 1] not in "_>"), 0)
    if not cut or _first_unclosed_opener(settled[:cut]) is not None:
        return 0
    _opener, open_ended = _BLOCKS[2]
    return cut if all(m.end() < cut for m in open_ended.finditer(settled[:cut])) else 0


def _pending_from(text: str) -> int:
    """Index where ``text`` stops being safe to emit, i.e. the start of either

    * a trailing **unterminated token** (a ``<`` with no ``>`` yet — ``"<|chan"``),
    * a trailing **token whose name is still growing** (:func:`_unsettled_name_start`), or
    * an **unclosed block opener** (everything after it may yet be dropped).

    ``len(text)`` means the whole string is settled. This is what makes the streaming
    filter non-retracting: it only ever emits ``text[:_pending_from(text)]``. A ``<``
    that already HAS its ``>`` is settled — treating it as partial used to cut a
    complete ``<think>…</think>`` in half and emit the reasoning as an orphan."""
    pending = len(text)
    tail = text.rfind("<")
    if tail >= 0 and ">" not in text[tail:] and len(text) - tail <= _MAX_PARTIAL:
        pending = tail
    unsettled = _unsettled_name_start(text[:pending])
    if unsettled is not None:
        pending = unsettled
    # The cuts above can land inside a block, so re-check the candidate PREFIX until no
    # unclosed opener remains (strictly decreasing → terminates).
    while (unclosed := _first_unclosed_opener(text[:pending])) is not None:
        pending = unclosed
    return pending


class ThinkingMarkerFilter:
    """Incremental :func:`strip_thinking_markers` for streamed deltas.

    A marker can be split across SSE frames (``"<|chan"`` + ``"nel>"``), so filtering
    each delta on its own would leak the halves. ``feed`` re-derives the clean text from
    the turn since the last safe cut (:func:`_safe_cut`), emits only the part that is
    settled
    (:func:`_pending_from`), and returns the newly settled suffix; ``flush`` releases
    the rest at end of stream (where an unclosed opener becomes an orphan: tag dropped,
    text kept — same answer the blocking path would give).

    Buffering the raw turn costs nothing extra: the gateway already accumulates the
    full text for its terminal event. One instance per stream; not thread-safe.
    """

    def __init__(self, *, path: str = "stream") -> None:
        self._path = path
        self._raw = ""
        self._emitted = ""
        #: TD-0506: ``_raw[:_base]`` is settled AND ends outside every marker, so it is
        #: never re-stripped — each delta costs O(unsettled tail), not O(whole turn).
        self._base = 0
        self._removed = 0

    def feed(self, delta: str) -> str:
        """Absorb one delta; return the newly settled text (possibly empty)."""
        if not delta:
            return ""
        self._raw += delta
        tail = self._raw[self._base:]
        settled = _pending_from(tail)
        clean, removed = _strip(tail[:settled], trim=False)
        out = self._take(clean)
        cut = _safe_cut(tail[:settled])
        if cut:
            # ``tail[cut:settled]`` holds no ``<`` (see _safe_cut), so it is its own clean
            # text — already emitted as itself, and the restart re-derives it identically.
            self._base += cut
            self._removed += removed
            self._emitted = tail[cut:settled]
        return out

    def flush(self) -> str:
        """End of stream: strip the unsettled rest and release whatever is left."""
        clean, removed = _strip(self._raw[self._base:], trim=False)
        _count(self._path, self._removed + removed)
        out = self._take(clean)
        self._raw = ""
        self._emitted = ""
        self._base = 0
        self._removed = 0
        return out

    def _take(self, clean: str) -> str:
        """The not-yet-emitted suffix of ``clean`` (never retracts what was emitted).

        ``clean`` is re-derived from the whole turn every delta, so it MUST keep growing
        as a prefix of itself — that is what :func:`_pending_from` guarantees. If a
        future marker-vocabulary change ever breaks the guarantee, SAY SO (a warning
        naming the path) and resume from the common prefix: garbled-but-visible beats a
        silently mangled answer, and the log is the trail back here (rules §0 #4).
        """
        done = self._emitted
        if not clean.startswith(done):
            keep = 0
            while keep < min(len(done), len(clean)) and done[keep] == clean[keep]:
                keep += 1
            logger.warning(
                "thinking-marker filter retracted %d char(s) of already-streamed text "
                "(path=%s) — resuming from the common prefix",
                len(done) - keep, self._path,
            )
            self._emitted = clean
            return clean[keep:]
        if len(clean) <= len(done):
            return ""
        self._emitted = clean
        return clean[len(done):]


__all__ = ["ThinkingMarkerFilter", "strip_thinking_markers"]
