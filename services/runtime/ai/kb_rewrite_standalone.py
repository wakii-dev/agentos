"""The rewrite's OUTPUT contract: a resolved question must be REPEATABLE and STANDALONE.

:mod:`kb_rewrite` wraps the rewrite model on the INPUT side (redacted history as
data, a deterministic standalone gate) and validates the output against invented
numbers / invented business units / an echo of an earlier question. Two properties
of the output were never checked, and both were measured as lost answers on golden
``20261020-w3-kind-t0-s200-seed11`` (multiturn ``verdict_accuracy`` 0.8611, 15/108
turns missed — wave-3 Stage 5 fix round 2):

**1 · REPEATABLE.** The composer's sampling was pinned in round 1
(:data:`kb_answer_prompt.TEMPERATURE`), but the rewrite's own call was still made at
the provider default, so the question the WHOLE grounding chain runs on — retrieval
query, scope dictionary, cache key, composer prompt — was a sample. Replaying the
same 15 turns in the same conversations produced three different outcomes for the
same input (``g_multi_000354#1``: ``needs_clarify`` on replay vs ``abstained`` in
the run; ``g_multi_000561#3`` and ``g_multi_000164#1`` flipped to ``answered``).
A decision the golden scores as a fact must not be a sample, so
:data:`TEMPERATURE` is greedy — the same reason, the same number, one tier down.

**2 · STANDALONE.** The rewrite is *defined* as "a question that can be searched
without the conversation", and :func:`kb_anaphora.self_contained` is the repo's
definition of that — but it only ever gated the rewrite's INPUT. Nothing read it
back on the OUTPUT, so the resolved question kept its conversational frame and the
grounding chain was asked a question the corpus cannot answer:

===========================  =================================================
resolved question (measured)  what the composer was asked
===========================  =================================================
"**Thế nếu** các hành vi bị   a CONDITION ("what if …?") — while the pool held
cấm theo nội quy lao động     the exact Q&A row *"Các hành vi bị cấm theo nội
**thì thế nào ạ?**"           quy lao động công ty gồm những gì? → TRẢ LỜI:
                              tham khảo Nội quy lao động tại FPT QMS …"*, i.e.
                              the golden reference answer, verbatim
"Thủ tục … mua hàng           a COMPARISON against a referent that is not in
**có khác không?**"           the question — no policy document states a
                              difference, so the honest answer is "no evidence"
===========================  =================================================

Both abstained with ``composer_no_answer`` over a pool CONTAINING the answer.

Fixing that by asking the model for better prose would be the banned direction
(rules.md §G0 invariant 2). The frame is not content — it is the part of the
utterance the thread supplies — so removing it is a deterministic text operation,
and that is what :func:`repair` is: edge-anchored, additive-safe (it only ever
DROPS frame tokens and appends a plain interrogative), diacritic-preserving, and
re-validated by :func:`kb_rewrite.validate_rewrite` like any model output.

Why a repair and not a rejection (the shape R-9 uses for a swap): rejecting falls
back to the RAW question, which carries the very same frame — measured on
``g_multi_000080#2``, where the model returned the question unchanged and the turn
abstained on a pool whose first passage was the reference answer. There is nothing
to fall back to, so the frame has to be removed rather than voted on.

Vocabulary ownership: :data:`kb_anaphora.LEAD` and :data:`kb_anaphora.TRAIL` stay
the one home for "what is an anaphoric frame" and are READ here unchanged — this
module adds only the two shapes that measurement showed missing from it
(:data:`CONTRAST`, :data:`PARTICLE`) and keeps them out of
:func:`kb_anaphora.has_frame` on purpose: that predicate also decides R-9's first
condition and the input gate, and this round changes neither.
"""
from __future__ import annotations

import logging
import re
from typing import Sequence

from . import metrics as _ai_metrics

from . import kb_anaphora as anaphora
from . import kb_scope as scope_mod

logger = logging.getLogger("agentos.runtime.ai.kb_rewrite")

#: Sampling temperature for the rewrite model call. Greedy: see §1 of the header.
#: Same policy as :data:`kb_answer_prompt.TEMPERATURE`, stated once per door.
TEMPERATURE = 0.0

#: The COMPARATIVE frame: "… có khác không?", "… khác gì?", "… có khác so với X
#: không?". It is anaphoric in exactly the way :data:`kb_anaphora.TRAIL` is — the
#: thing being compared against lives in the thread — but it was missing from that
#: vocabulary, so four of the measured turns passed
#: :func:`kb_anaphora.self_contained` while being unanswerable alone.
#:
#: The two look-behinds keep an INDEFINITE "khác" ("có cách **nào khác** không?",
#: "còn **gì khác** không?") out: there "khác" means *other*, it is the employee's
#: content, and stripping it would change the question.
CONTRAST = re.compile(
    r"(?<!\bnao )(?<!\bgi )\b(thi |ma )?"
    r"(co khac khong|khac gi khong|khac gi|co gi khac khong|co giong khong|"
    r"co giong nhau khong|khac nhau khong|co khac (so )?voi [^?]{1,100}? khong)"
    r"\s*[?.!]*$")

#: Politeness / address particles that sit AFTER a tail ("… thì thế nào **ạ**?",
#: "… thì tính sao **bạn**?"). They are only ever dropped when a real tail is found
#: underneath them (:func:`_strip_tail`), never on their own — "Lương của em?" must
#: keep "em", which is why this is not folded into :data:`CONTRAST`.
PARTICLE = re.compile(r"\b(a|ah|ak|nhe|nhi|vay|ban|em|anh|chi)\b\s*[?.!]*$")

#: Does what is LEFT after the frame still ask something? A wh-word anywhere, or a
#: yes/no tail at the end. When it does, no interrogative is appended — that is
#: what stops "… có được hưởng không **như thế nào?**" and, measured on the first
#: round, "… thì tính sao bạn **như thế nào?**": the ellipsis family ("thì sao",
#: "tính sao", "ra sao", "làm sao") IS an interrogative, so ``sao`` counts.
ASKS = re.compile(
    r"\b(la gi|gi|nao|bao nhieu|bao lau|o dau|khi nao|the nao|sao|ai|may)\b"
    r"|(khong|chua|phai khong|dung khong|duoc khong)\s*[?.!]*$")

#: The plain information request a stripped frame is replaced with. Measured, not
#: chosen: on the A/B of the Stage-5 diagnosis the same subject answered 7/9 and
#: 3/3 in this form and 0/9 and 3/10 with the comparative frame kept.
PLAIN_INTERROGATIVE = "như thế nào?"

#: Max politeness particles peeled off while looking for a tail underneath.
MAX_PARTICLES = 2

REWRITE_STANDALONE = _ai_metrics.KB_REWRITE_STANDALONE  # declared once in ai/metrics.py (T-3)


def _folded(tokens: list[str]) -> tuple[str, list[int]]:
    """``(folded text, char offset of each token in it)`` — the alignment that lets
    a pattern written on FOLDED text cut the ORIGINAL, diacritics intact.

    One folded token per original token (``str.split`` leaves no whitespace inside
    a token and :func:`kb_scope.fold` maps characters 1:1), so the offsets stay
    exact even when folding shortens a token.
    """
    parts: list[str] = []
    offsets: list[int] = []
    cursor = 0
    for token in tokens:
        folded = scope_mod.fold(token)
        offsets.append(cursor)
        parts.append(folded)
        cursor += len(folded) + 1
    return " ".join(parts), offsets


def _strip_prefix(tokens: list[str], pattern: re.Pattern[str]) -> tuple[list[str], bool]:
    """Drop the leading tokens ``pattern`` covers (``^``-anchored), or nothing.

    Never returns an empty token list: a question that is ONLY a frame has no
    content to search, and the raw text is a better search string than "".
    """
    joined, offsets = _folded(tokens)
    match = pattern.match(joined)
    if not match:
        return tokens, False
    cut = next((i for i, off in enumerate(offsets) if off >= match.end()), len(tokens))
    kept = tokens[cut:]
    return (kept, True) if kept else (tokens, False)


def _strip_suffix(tokens: list[str], pattern: re.Pattern[str]) -> tuple[list[str], bool]:
    """Drop the trailing tokens ``pattern`` covers (``$``-anchored), or nothing."""
    joined, offsets = _folded(tokens)
    match = pattern.search(joined)
    if not match:
        return tokens, False
    cut = next((i for i, off in enumerate(offsets) if off >= match.start()), len(tokens))
    kept = tokens[:cut]
    return (kept, True) if kept else (tokens, False)


def _strip_tail(tokens: list[str]) -> tuple[list[str], bool]:
    """Remove the COMPARATIVE tail, politeness particles included.

    An anaphoric TRAIL (:data:`kb_anaphora.TRAIL` — "… thì sao?", "… thì thế nào
    ạ?") is deliberately NOT removed, and that is a MEASUREMENT, not a taste: the
    first round of this fix stripped it and replaced it with
    :data:`PLAIN_INTERROGATIVE`, which cost four turns that had answered before
    (``g_multi_000415#3``, ``g_multi_000846#2``, ``g_multi_000844#1``,
    ``g_multi_000505#1`` — golden ``20261020-w3-kind-r2`` vs ``…-t0``). The reason
    is visible in the corpus: a Q&A row asks *"… thì làm thế nào?"*, so "thì thế
    nào" is the question's OWN interrogative and the thread adds nothing to it. A
    comparative tail is the opposite — "có khác không?" is only meaningful against
    a referent the question does not name — so that one goes.

    Particles are peeled one at a time and only kept off when a comparative tail
    turns up underneath; ``"Lương của em?"`` is returned untouched.
    """
    held = list(tokens)
    for _ in range(MAX_PARTICLES + 1):
        kept, hit = _strip_suffix(held, CONTRAST)
        if hit:
            return kept, True
        held, hit = _strip_suffix(held, PARTICLE)
        if not hit:
            return tokens, False
    return tokens, False


def _is_frame_only(tokens: list[str]) -> bool:
    """``True`` ⇒ what is left is ONLY frame ("Vậy còn thì sao?" minus its opener).

    There is no subject to ask about, so the raw utterance is the best search
    string there is — appending an interrogative to a bare tail would invent a
    question ("Thì sao như thế nào?") that the employee never asked.
    """
    joined, _ = _folded(tokens)
    return bool(anaphora.LEAD.fullmatch(joined) or anaphora.TRAIL.fullmatch(joined)
                or CONTRAST.fullmatch(joined) or PARTICLE.fullmatch(joined))


def framed(question: str) -> tuple[str, ...]:
    """Which EDGES of ``question`` carry a frame: ``()`` ⇒ it stands alone (pure).

    The output-side counterpart of :func:`kb_rewrite.is_standalone_question`, and
    deliberately narrower — only the two edges :func:`repair` removes:

    ``lead``
        an anaphoric OPENER (:data:`kb_anaphora.LEAD`): "**Thế nếu** … thì thế
        nào?" asks a CONDITION whose condition lives in the thread;
    ``contrast``
        a COMPARATIVE tail (:data:`CONTRAST`) with no referent in the question.

    A mid-sentence demonstrative (:data:`kb_anaphora.DEICTIC`) is NOT read here —
    cutting one out of the middle of a sentence would leave ungrammatical text,
    and that pattern also mis-fires on folded business nouns ("hồ sơ" → "ho so"
    matches the bare pronoun "họ"), which is filed as debt (TD-0571) rather than
    fixed by a word list. An anaphoric TRAIL is not read either — see
    :func:`_strip_tail` for the measurement that excluded it.
    """
    tokens = (question or "").split()
    if not tokens:
        return ()
    body, lead = _strip_prefix(tokens, anaphora.LEAD)
    _, tail = _strip_tail(body)
    return tuple(part for part, hit in (("lead", lead), ("contrast", tail)) if hit)


def repair(question: str) -> str:
    """``question`` with its conversational frame removed (pure, idempotent).

    Returns the input UNCHANGED when there is no frame to remove — the common case,
    which is what keeps this free for a resolved question that already stands alone.
    Otherwise: drop the frame tokens, keep every content token exactly as written
    (diacritics included), and append :data:`PLAIN_INTERROGATIVE` unless what is
    left already asks something.
    """
    tokens = (question or "").split()
    if not tokens:
        return question
    body, lead = _strip_prefix(tokens, anaphora.LEAD)
    body, tail = _strip_tail(body)
    if not (lead or tail) or _is_frame_only(body):
        return question
    out = " ".join(body).rstrip(" ,;:.!?-")
    if not out:
        return question
    if not ASKS.search(scope_mod.fold(out)):
        out = f"{out} {PLAIN_INTERROGATIVE}"
    elif not out.endswith("?"):
        out = f"{out}?"
    out = out[0].upper() + out[1:]
    parts = (("lead",) if lead else ()) + (("contrast",) if tail else ())
    for part in parts:
        REWRITE_STANDALONE.labels(part=part).inc()
    # COUNT + shape only: the text is employee content and may not reach a log
    # line (R-10 / ADR-0050 §5).
    logger.info("kb rewrite: resolved question was not standalone (%s) — frame removed",
                "+".join(parts))
    return out


def first_line(raw: str) -> str:
    """The model's question, with wrapper noise removed.

    Small models like to answer in a labelled or quoted form; stripping that is
    normalisation, NOT trust — :func:`kb_rewrite.validate_rewrite` still has to pass.
    """
    text = " ".join((raw or "").split())
    for line in (raw or "").splitlines():
        if line.strip():
            text = " ".join(line.split())
            break
    text = re.sub(r"^(câu hỏi đầy đủ|standalone question|rewrite|output)\s*[:\-]\s*",
                  "", text, flags=re.IGNORECASE)
    return text.strip().strip('"\u201c\u201d\u2018\u2019\'')


# ── what a rewrite NAMES (read by :func:`kb_rewrite.validate_rewrite`; moved here from
# :mod:`kb_rewrite` for its 500-LOC budget, #2868 — re-exported there, one definition) ──

#: Digit runs, with grouping separators between digits folded away first, so
#: "450.000" is ONE number (450000) and "12/05/2026" is three (12, 05, 2026).
_GROUPED = re.compile(r"(?<=\d)[.,](?=\d)")
_DIGITS = re.compile(r"\d+")


def numbers_in(text: str) -> set[str]:
    """Every number/date component in ``text``, normalised for comparison.

    Leading zeros are kept ("05" ≠ "5") on purpose: a rewrite that turns a date
    component into a different literal is still a changed question.
    """
    return set(_DIGITS.findall(_GROUPED.sub("", text or "")))


def scope_ids_in(text: str, scopes: Sequence[scope_mod.ScopeRow]) -> set[int]:
    """Business units NAMED in ``text`` — the same dictionary lookup the scope
    protocol uses, so "the rewrite added a BU" means exactly what stage S would
    act on (one definition, two readers)."""
    return {s.id for s in scope_mod.match_explicit_scopes(text or "", scopes)}


__all__ = [
    "ASKS", "CONTRAST", "MAX_PARTICLES", "PARTICLE", "PLAIN_INTERROGATIVE",
    "REWRITE_STANDALONE", "TEMPERATURE", "first_line", "framed", "numbers_in", "repair",
    "scope_ids_in",
]
