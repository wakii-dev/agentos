"""Which slot a stated code belongs to — read from the words right before it (#2076).

Harness component: **Context** (a value is grounded in the words the person wrote next
to it, deterministically — no model). Used by :func:`.slots.fill_deterministic` for
``pattern`` slots only, after every reading of the turn is listed and before
``_exclusive``.

**Cue.** A slot's cue is the head of its own label (``label`` / ``title`` /
``description``; the name, split on ``_``/``-``, when it has none), accent-folded, with
a parenthesised note and the leading generic words (``mã``, ``số``, ``code``, ``id``)
dropped: «Mã đơn hàng» → ``đơn hàng``, «Mã giao dịch thanh toán» → ``giao dịch thanh
toán``, «Mã ticket Jira» → ``ticket jira``. A value is NAMED for a slot when the words
right before it (at most :data:`WINDOW` words, after skipping up to two filler words such
as ``số`` / ``là`` / ``mã``) are the first 1…n words of that cue — ``đơn 3128…``,
``đơn hàng số 3128…``, ``giao dịch TXN-123``.

**Rule.** A value named for EXACTLY ONE of the slots that read it belongs to that slot:
it is no longer a reading of the other slots, and the slot drops its bare-word readings
(a plain word of the sentence that its loose pattern happens to accept). A value named
for two slots (two labels with the same head) stays a reading of both — ambiguous,
asked. Another code-like reading of the slot is kept (``đơn A và B`` stays ambiguous).

**Stated.** A reading that is not a bare word (a code with a digit, ``_`` or ``-``, a
date, a number, a named choice, a quoted text) or that was named for the slot is a value
the person stated: an ambiguous slot with one is asked, required or not (:func:`stated`).

Decision (#2076): the cue is derived from the label a person reads on the form, not
declared as new input data — every pack input already has a label, and a new keyword
would leave every existing input without the fix. A declared alias list can be added
later if a label ever reads badly as a cue.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from .slot_values import Candidates, fold

#: Leading words of a label that name no slot in particular (dropped from the cue) —
#: also the fillers that may sit between a cue and its value.
GENERIC = frozenset({"ma", "so", "code", "id"})
_FILLERS = GENERIC | {"la"}
#: The most cue words compared right before a value.
WINDOW = 4
_WORD = re.compile(r"[a-z0-9]+")
_NOTE = re.compile(r"\([^)]*\)")


def cue_of(label: str, name: str = "") -> tuple[str, ...]:
    """The folded cue words of a slot (``()`` = the slot has no usable cue)."""
    source = _NOTE.sub(" ", label or "") if (label or "").strip() else \
        re.sub(r"[_-]+", " ", name or "")
    words = _WORD.findall(fold(source))
    while words and words[0] in GENERIC:
        words.pop(0)
    return tuple(words[:WINDOW])


def _named_at(folded: str, start: int, cue: tuple[str, ...]) -> bool:
    before = _WORD.findall(folded[max(0, start - 120):start])
    for _ in range(2):
        if before and before[-1] in _FILLERS:
            before.pop()
    return any(tuple(before[-k:]) == cue[:k] for k in range(1, len(cue) + 1)
               if len(before) >= k)


def _starts(found: Candidates, value: Any) -> list[int]:
    return [f.span[0] for f in (*found.months, *found.dates, *found.tokens, *found.quoted)
            if f.value == value]


def bare_word(value: Any) -> bool:
    """A reading made of letters only — a word of the sentence, not a code."""
    return isinstance(value, str) and value.isalpha()


def stated(values: Sequence[Any], named: Sequence[Any] = (), *, vague: Any = None) -> bool:
    """At least one reading is a value the person stated (see module docstring)."""
    return any(v is not vague and (v in named or not bare_word(v)) for v in values)


def resolve(specs: Sequence[Any], readings: Mapping[str, list[Any]], found: Candidates,
            *, vague: Any) -> tuple[dict[str, list[Any]], dict[str, list[Any]]]:
    """``(readings, named)`` after the cue rule (module docstring). ``specs`` = the
    pattern slots to read cues for; other slots' readings only lose values named for
    one of them. ``named[slot]`` = the values named for that slot alone."""
    by_value: dict[Any, list[str]] = {}
    for spec in specs:
        cue = cue_of(spec.description, spec.name)
        if not cue:
            continue
        for value in readings.get(spec.name, ()):
            if value is not vague and any(_named_at(found.folded, s, cue)
                                          for s in _starts(found, value)):
                by_value.setdefault(value, []).append(spec.name)
    owner = {v: names[0] for v, names in by_value.items() if len(names) == 1}
    out: dict[str, list[Any]] = {}
    named: dict[str, list[Any]] = {}
    for name, values in readings.items():
        mine = [v for v in values if owner.get(v) == name]
        rest = [v for v in values if v not in owner]
        if mine:
            named[name] = mine
            rest = [v for v in rest if v is vague or not bare_word(v)]
        out[name] = mine + rest
    return out, named


__all__ = ["GENERIC", "WINDOW", "bare_word", "cue_of", "resolve", "stated"]
