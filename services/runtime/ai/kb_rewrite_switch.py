"""Deterministic "switch business unit" follow-up (R-29 + R-30, Harness · Context).

"Còn Điện máy thì sao?" after a question about ICT is the most common follow-up
in a policy chat, and it is the one a small rewrite model most often declines
("unsure") because the question has no verb of its own. The meaning is not
ambiguous though: *the previous question, with the unit swapped*. This module
builds exactly that by span substitution — no model call — so the resolved
question contains only words already present in the conversation:

* the base is the most recent prior USER turn that names exactly one unit;
* the old unit's matched span is replaced by the new unit's span **as the user
  typed it** in the current question.

It returns ``None`` whenever that shape is not met (no unit named, several
named, the same unit as before, no base turn) — the caller then keeps its normal
"ask back" path. The result is still passed through
:func:`kb_rewrite.validate_rewrite` by the caller, so this is a candidate
generator, not a bypass of the checker.

D-13 (spec ``kb-faq-generation-coverage``, #2817): the unit is ONE slot of the
conversation state. The span primitives here (:func:`token_spans`,
:func:`replace_span`) are the ONE way a resolved question is edited — the unit
switch below and the subject-slot check (:mod:`kb_rewrite_slots`) both cut text
through them, so an edit only ever moves words the conversation already holds.
"""
from __future__ import annotations

import logging
import re
import time
import unicodedata
from typing import Any, Sequence

from . import kb_scope as scope_mod

logger = logging.getLogger("agentos.runtime.ai.kb_rewrite")
_WORD = re.compile(r"\w+")
#: The same extra folds as :func:`kb_scope.fold` that NFD cannot decompose.
_EXTRA = str.maketrans({"đ": "d", "Đ": "D"})


def _aligned_fold(text: str) -> str:
    """Fold character-by-character so index ``i`` of the result maps to index
    ``i`` of the (NFC) input — needed to cut the ORIGINAL span out of the text.
    Whitespace is NOT collapsed (that would break the alignment)."""
    out = []
    for ch in text:
        base = unicodedata.normalize("NFD", ch.translate(_EXTRA))
        base = "".join(c for c in base if not unicodedata.combining(c)).lower()
        out.append(base[:1] if base else " ")
    return "".join(out)


def token_spans(text: str) -> list[tuple[str, int, int]]:
    """``(folded token, start, end)`` per word of the NFC ``text`` — offsets index
    the ORIGINAL text, so a slot can be cut out with its own spelling intact."""
    return [(m.group(), m.start(), m.end())
            for m in _WORD.finditer(_aligned_fold(unicodedata.normalize("NFC", text or "")))]


def replace_span(text: str, start: int, end: int, new: str) -> str:
    """``text`` with ``[start, end)`` replaced by ``new``, whitespace re-collapsed."""
    text = unicodedata.normalize("NFC", text or "")
    return " ".join((text[:start] + new + text[end:]).split())


def _span(text: str, scope: scope_mod.ScopeRow) -> tuple[int, int] | None:
    """First word-bounded match of any label/alias of ``scope`` in ``text``."""
    folded = _aligned_fold(text)
    best: tuple[int, int] | None = None
    # The SAME needle set stage S matches with (label, aliases, unit name) — one
    # definition, so "named" and "where is it named" can never disagree.
    for raw in scope_mod._needles(scope):
        needle = " ".join(raw.split())
        if len(needle) <= 1:
            continue
        pattern = r"\s+".join(re.escape(part) for part in needle.split(" "))
        m = re.search(rf"(?<!\w){pattern}(?!\w)", folded)
        # Prefer the LONGEST match ("FPTShop · Điện máy" over "Điện máy").
        if m and (best is None or (m.end() - m.start()) > (best[1] - best[0])):
            best = (m.start(), m.end())
    return best


def switch_unit_question(
    question: str,
    history: Sequence[dict[str, str]],
    scopes: Sequence[scope_mod.ScopeRow],
) -> str | None:
    """The previous question re-targeted at the unit named in ``question``."""
    question = unicodedata.normalize("NFC", question or "")
    named = scope_mod.match_explicit_scopes(question, scopes)
    if len(named) != 1:
        return None
    new = named[0]
    new_span = _span(question, new)
    if new_span is None:
        return None
    new_text = question[new_span[0]:new_span[1]]
    for row in reversed(list(history or ())):
        if str(row.get("role")) != "user":
            continue
        base = unicodedata.normalize("NFC", str(row.get("content") or ""))
        prior = scope_mod.match_explicit_scopes(base, scopes)
        if len(prior) != 1:
            continue  # this turn did not pin ONE unit — look further back
        old = prior[0]
        if old.id == new.id:
            return None  # same unit: not a switch, nothing to resolve here
        old_span = _span(base, old)
        if old_span is None:
            return None
        return replace_span(base, old_span[0], old_span[1], new_text)
    return None


def unit_switch(
    question: str, history: Sequence[dict[str, str]], scopes: Sequence[scope_mod.ScopeRow],
    *, turn_id: str, started: float,
) -> Any | None:
    """Deterministic fallback for "Còn <ngành khác> thì sao?" inside the rewrite stage
    (moved from ``kb_rewrite._unit_switch``, behaviour unchanged). The candidate is
    validated like any model output."""
    from . import kb_anaphora as anaphora
    from . import kb_rewrite as rw

    candidate = switch_unit_question(question, history, scopes)
    if not candidate:
        return None
    history_text = "\n".join(str(r.get("content") or "") for r in history)
    if rw.validate_rewrite(candidate, question=question, history_text=history_text,
                           scopes=scopes,
                           prior_user_turns=anaphora.prior_user_questions(history)):
        return None
    logger.info("kb turn %s: follow-up resolved by unit switch", turn_id)
    rw._record(rw.OUTCOME_APPLIED, time.perf_counter() - started)
    return rw.Rewrite(question=candidate, standalone_question=candidate,
                      outcome=rw.OUTCOME_APPLIED, detail=(rw.DETAIL_UNIT_SWITCH,))


__all__ = ["replace_span", "switch_unit_question", "token_spans", "unit_switch"]
