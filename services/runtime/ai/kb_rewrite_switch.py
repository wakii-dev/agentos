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
"""
from __future__ import annotations

import re
import unicodedata
from typing import Sequence

from . import kb_scope as scope_mod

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
        return (base[:old_span[0]] + new_text + base[old_span[1]:]).strip()
    return None


__all__ = ["switch_unit_question"]
