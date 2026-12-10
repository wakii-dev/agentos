"""A button PRESS on an ask-back is resolved from its own ask-back (#3003, R-10/R-12).

Split out of ``kb_clarify`` / ``kb_followup_topic`` (both sit at the 500-LOC budget).
A press answers the ask-back; it is not a follow-up, so neither the R-9 pin nor the
R-29 model rewrite may read the thread's EARLIER presses into it (measured on dev:
press B was rewritten to press A's wording, pinned to it and refused).
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from . import kb_clarify as clarify


def ask_back_row(rows: Iterable[Any] | None, section_id: Any) -> dict[str, Any] | None:
    """The NEWEST assistant row whose ask-back offered ``section_id``.

    Not just the newest assistant row: a second click in the same bubble arrives
    after the first click's ANSWER, which carries no options. User rows also carry
    ``clarify_options`` (the picked one), so only assistant rows count. Pure.
    """
    try:
        wanted = int(section_id)
    except (TypeError, ValueError):
        return None
    for row in reversed(list(rows or ())):
        if not isinstance(row, dict) or row.get("role") != "assistant":
            continue
        if any(o.section_id == wanted
               for o in clarify.options_from_rows(row.get("clarify_options"))):
            return row
    return None


def picked_question(rows: Iterable[Any] | None, section_id: Any) -> str:
    """The standalone question of the ask-back that offered the button, or ``""``.

    Only that ask-back row is consulted, never a later reply: a reply to an earlier
    press carries that press's rewrite. ``""`` ⇒ the question was asked as typed.
    """
    asked = ask_back_row(rows, section_id)
    return str((asked or {}).get("standalone_question") or "").strip()


def picked(turn: Any, section_id: Any) -> Any:
    """The :class:`kb_rewrite.Rewrite` of a turn that is a button press. No model call.

    Keeps the ask-back's own resolution when it had one (the line the first press
    used), else the question as typed.
    """
    from . import kb_formulations as formulations
    from . import kb_rewrite as rewrite_mod
    from .kb_followup_topic import _rows

    earlier = picked_question(_rows(turn), section_id)
    if not earlier:
        return rewrite_mod.Rewrite(
            question=getattr(turn, "clean_question", ""),
            outcome=rewrite_mod.OUTCOME_SKIPPED)
    formulations.adopt(turn, earlier)
    return rewrite_mod.Rewrite(
        question=earlier, standalone_question=earlier,
        outcome=rewrite_mod.OUTCOME_CACHE_HIT)


__all__ = ["ask_back_row", "picked", "picked_question"]
